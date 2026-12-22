import ast
from pathlib import Path

from .types import VitrifySyntaxError, VitrifyTypeError

_ALLOWED_STMTS = (ast.FunctionDef, ast.ClassDef, ast.ImportFrom, ast.Assign, ast.AnnAssign, ast.AugAssign, ast.If, ast.While, ast.With, ast.Return, ast.Pass, ast.Expr, ast.For)
_ALLOWED_EXPR = (ast.Name, ast.Constant, ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp, ast.Call, ast.Subscript, ast.Attribute)


class VitrifyParser(ast.NodeVisitor):
    """Parse and validate the statically typed Vitrify Python subset."""
    def __init__(self, filename: str = "<unknown>"):
        self.filename = filename
        self.function_depth = 0
        self.declared_names: set[str] = set()
        self.module_names: set[str] = set()
        self.virtual_space_depth = 0
        self.comptime_depth = 0
        self.array_lengths: dict[str, int] = {}
        self.pointer_maybe_null: set[str] = set()

    def parse(self, source: str) -> ast.Module:
        try:
            tree = ast.parse(source, filename=self.filename)
        except SyntaxError as exc:
            raise VitrifySyntaxError(exc.msg, self.filename, exc.lineno or 1) from exc
        self.visit(tree)
        self._analyze_null_flow(tree)
        return tree

    def parse_file(self, path: str | Path) -> ast.Module:
        path = Path(path)
        self.filename = str(path)
        return self.parse(path.read_text(encoding="utf-8"))

    def error(self, node: ast.AST, message: str, type_error: bool = False):
        cls = VitrifyTypeError if type_error else VitrifySyntaxError
        raise cls(message, self.filename, getattr(node, "lineno", 1))

    def generic_visit(self, node: ast.AST):
        if isinstance(node, ast.Module):
            return super().generic_visit(node)
        if isinstance(node, ast.stmt) and not isinstance(node, _ALLOWED_STMTS):
            self.error(node, f"unsupported statement: {type(node).__name__}")
        if isinstance(node, ast.expr) and not isinstance(node, _ALLOWED_EXPR):
            self.error(node, f"unsupported expression: {type(node).__name__}")
        return super().generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef):
        valid_decorators = {"interrupt", "comptime"}
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name) and dec.id in valid_decorators:
                continue
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "on_interrupt" and len(dec.args) == 1 and not dec.keywords and isinstance(dec.args[0], ast.Name) and dec.args[0].id == "IRQ_TIMER":
                continue
            else:
                self.error(dec, "only @interrupt and @comptime are supported on functions")
        if node.args.vararg or node.args.kwarg or node.args.kwonlyargs or node.args.defaults:
            self.error(node, "variadic arguments, keyword-only arguments and defaults are unsupported")
        if node.returns is None:
            self.error(node, f"function '{node.name}' requires an explicit return type", True)
        for arg in (*node.args.posonlyargs, *node.args.args):
            if arg.annotation is None:
                self.error(arg, f"parameter '{arg.arg}' requires an explicit type", True)
        previous_names = self.declared_names
        self.declared_names = self.module_names | {child.target.id for child in ast.walk(node)
                                                   if isinstance(child, ast.AnnAssign) and isinstance(child.target, ast.Name)}
        self.function_depth += 1
        comptime = any(isinstance(d, ast.Name) and d.id == "comptime" for d in node.decorator_list)
        if comptime: self.comptime_depth += 1
        for stmt in node.body:
            self.visit(stmt)
        if comptime: self.comptime_depth -= 1
        self.function_depth -= 1
        self.declared_names = previous_names

    def visit_ClassDef(self, node: ast.ClassDef):
        for dec in node.decorator_list:
            if isinstance(dec, ast.Name) and dec.id in {"packed", "dataclass"}:
                continue
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "align" and len(dec.args) == 1 and not dec.keywords:
                value = dec.args[0]
                if not isinstance(value, ast.Constant) or not isinstance(value.value, int) or value.value <= 0 or value.value & (value.value - 1):
                    self.error(dec, "@align(N) requires a positive power-of-two integer")
                continue
            self.error(dec, "supported struct decorators are @dataclass, @packed and @align(N)")
        if node.bases or node.keywords:
            self.error(node, "struct inheritance and class keywords are unsupported")
        if not node.body:
            self.error(node, "struct must contain at least one typed field", True)
        for item in node.body:
            if not isinstance(item, ast.AnnAssign) or not isinstance(item.target, ast.Name):
                self.error(item, "struct bodies may contain only annotated fields")

    def visit_Assign(self, node: ast.Assign):
        if self.comptime_depth:
            self.visit(node.value)
            return
        def valid_target(target):
            return ((isinstance(target, ast.Name) and target.id in self.declared_names) or
                    (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id in self.declared_names))
        if any(not valid_target(target) for target in node.targets):
            self.error(node, "untyped variable assignment; declare it with an explicit annotation first", True)
        self.visit(node.value)

    def visit_AugAssign(self, node: ast.AugAssign):
        if self.comptime_depth:
            self.visit(node.value)
            return
        target = node.target
        valid = ((isinstance(target, ast.Name) and target.id in self.declared_names) or
                 (isinstance(target, ast.Subscript) and isinstance(target.value, ast.Name) and target.value.id in self.declared_names))
        if not valid:
            self.error(node, "compound assignment requires a previously typed variable or array element", True)
        self.visit(node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if isinstance(node.target, ast.Name) and isinstance(node.annotation, ast.Subscript) and isinstance(node.annotation.value, ast.Name) and node.annotation.value.id == "Array":
            sl = node.annotation.slice
            if isinstance(sl, ast.Tuple) and len(sl.elts) == 2 and isinstance(sl.elts[1], ast.Constant) and isinstance(sl.elts[1].value, int):
                self.array_lengths[node.target.id] = sl.elts[1].value
        if node.value is not None:
            self.visit(node.value)

    def visit_List(self, node: ast.List):
        if not self.comptime_depth: self.error(node, "dynamic list is unsupported; use Array[T, N]")
        for elt in node.elts: self.visit(elt)

    def visit_For(self, node: ast.For):
        if not self.comptime_depth: self.error(node, "for loops are supported only inside @comptime functions")
        if node.orelse: self.error(node, "for-else is unsupported")
        self.visit(node.iter)
        for stmt in node.body: self.visit(stmt)

    def visit_Subscript(self, node: ast.Subscript):
        if isinstance(node.value, ast.Name) and node.value.id in self.array_lengths:
            index = node.slice
            length = self.array_lengths[node.value.id]
            value = index.value if isinstance(index, ast.Constant) and isinstance(index.value, int) else (-index.operand.value if isinstance(index, ast.UnaryOp) and isinstance(index.op, ast.USub) and isinstance(index.operand, ast.Constant) and isinstance(index.operand.value, int) else None)
            if value is not None and not 0 <= value < length:
                self.error(node, f"array index {value} is out of bounds for length {length}", True)
        self.generic_visit(node)

    def visit_Expr(self, node: ast.Expr):
        self.visit(node.value)

    def visit_Return(self, node: ast.Return):
        if not self.function_depth:
            self.error(node, "return is only valid inside a function")
        if self.virtual_space_depth:
            self.error(node, "return inside virtual_space is unsupported because it would bypass register restoration")
        if node.value:
            self.visit(node.value)

    def visit_Yield(self, node: ast.Yield):
        self.error(node, "yield/generators are unsupported")

    visit_YieldFrom = visit_Yield

    def visit_Try(self, node: ast.Try):
        self.error(node, "try/except is unsupported")

    def visit_Dict(self, node: ast.Dict):
        self.error(node, "dict is unsupported in statically compiled code")

    def visit_List(self, node: ast.List):
        if self.comptime_depth:
            for item in node.elts: self.visit(item)
            return
        self.error(node, "dynamic list is unsupported; use Array[T, N]")

    def visit_Attribute(self, node: ast.Attribute):
        if node.attr == "append":
            if self.comptime_depth: return
            self.error(node, "list.append is unsupported; dynamic lists are not available")
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call):
        if isinstance(node.func, ast.Attribute) and node.func.attr == "append":
            if self.comptime_depth:
                for arg in node.args: self.visit(arg)
                return
            self.error(node, "list.append is unsupported; dynamic lists are not available")
        if isinstance(node.func, ast.Attribute):
            supported = node.func.attr in {"high", "low"} and isinstance(node.func.value, ast.Call) and isinstance(node.func.value.func, ast.Name) and node.func.value.func.id == "Pin"
            supported = supported or (node.func.attr == "map" and isinstance(node.func.value, ast.Name))
            if not supported:
                self.error(node.func, "only Pin(...).high/low() and PageTable.map(...) SDK methods are supported")
            self.visit(node.func.value)
            for arg in node.args: self.visit(arg)
            for kw in node.keywords: self.visit(kw.value)
            return
        if not isinstance(node.func, ast.Name):
            self.error(node.func, "only direct function calls and supported SDK methods are allowed")
        if isinstance(node.func, ast.Name) and node.func.id == "asm":
            if len(node.args) != 1 or not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                self.error(node, "asm requires a constant instruction string as its first argument")
            allowed_keywords = {"outputs", "inputs", "clobbers"}
            if any(kw.arg not in allowed_keywords for kw in node.keywords):
                self.error(node, "asm supports only outputs, inputs and clobbers keyword operands")
            for kw in node.keywords:
                if kw.arg == "clobbers":
                    if not isinstance(kw.value, (ast.List, ast.Tuple)) or any(not isinstance(v, ast.Constant) or not isinstance(v.value, str) for v in kw.value.elts):
                        self.error(kw.value, "asm clobbers must be a list/tuple of string literals")
                else:
                    if not isinstance(kw.value, (ast.List, ast.Tuple)):
                        self.error(kw.value, f"asm {kw.arg} must be a list/tuple of (constraint, expression) pairs")
                    for pair in kw.value.elts:
                        if not isinstance(pair, ast.Tuple) or len(pair.elts) != 2 or not isinstance(pair.elts[0], ast.Constant) or not isinstance(pair.elts[0].value, str):
                            self.error(pair, "asm operands must be (constraint_string, expression) pairs")
                        self.visit(pair.elts[1])
            return
        if isinstance(node.func, ast.Name) and node.func.id in {"volatile_read", "volatile_write"}:
            expected = {"volatile_read": (1, 1), "volatile_write": (2, 2)}[node.func.id]
            if not expected[0] <= len(node.args) <= expected[1] or node.keywords:
                self.error(node, f"{node.func.id} expects {expected[0]} positional argument(s)")
        arities = {"len": (1, 1), "cast": (2, 2), "addr_to_ptr": (2, 2), "inb": (1, 1), "outb": (2, 2), "lidt": (1, 1), "csrw": (2, 2), "csrr": (1, 1)}
        if isinstance(node.func, ast.Name) and node.func.id in arities:
            minimum, maximum = arities[node.func.id]
            if not minimum <= len(node.args) <= maximum or node.keywords:
                self.error(node, f"{node.func.id} expects {minimum} positional argument(s)")
        if isinstance(node.func, ast.Name) and node.func.id in {"csrw", "csrr"} and not (isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            self.error(node, f"{node.func.id} requires a CSR name string")
        for arg in node.args:
            self.visit(arg)
        for kw in node.keywords:
            self.visit(kw.value)

    def visit_If(self, node: ast.If):
        self.visit(node.test)
        before = set(self.pointer_maybe_null)
        narrowed = self._nonnull_name(node.test)
        if narrowed: self.pointer_maybe_null.discard(narrowed)
        for stmt in node.body: self.visit(stmt)
        self.pointer_maybe_null = set(before)
        for stmt in node.orelse: self.visit(stmt)
        self.pointer_maybe_null |= before

    def _nonnull_name(self, test):
        if not isinstance(test, ast.Compare) or len(test.ops) != 1 or len(test.comparators) != 1: return None
        left, right = test.left, test.comparators[0]
        op = test.ops[0]
        if isinstance(left, ast.Name) and isinstance(right, ast.Constant) and right.value is None and isinstance(op, (ast.IsNot, ast.NotEq)): return left.id
        if isinstance(right, ast.Name) and isinstance(left, ast.Constant) and left.value is None and isinstance(op, (ast.IsNot, ast.NotEq)): return right.id
        return None

    def _analyze_null_flow(self, tree):
        for fn in (x for x in tree.body if isinstance(x, ast.FunctionDef)):
            self.pointer_maybe_null = set()
            def walk(stmts, safe=frozenset()):
                for stmt in stmts:
                    if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and isinstance(stmt.annotation, ast.Subscript) and isinstance(stmt.annotation.value, ast.Name) and stmt.annotation.value.id == "ptr" and isinstance(stmt.value, ast.Constant) and stmt.value.value is None:
                        self.pointer_maybe_null.add(stmt.target.id)
                    if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant) and stmt.value.value is None:
                        for t in stmt.targets:
                            if isinstance(t, ast.Name): self.pointer_maybe_null.add(t.id)
                    def expressions(root):
                        stack = [root]
                        while stack:
                            current = stack.pop()
                            if current is not root and isinstance(current, ast.stmt): continue
                            yield current
                            stack.extend(child for child in ast.iter_child_nodes(current) if not isinstance(child, ast.stmt))
                    for n in expressions(stmt):
                        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "volatile_read" and n.args and isinstance(n.args[0], ast.Name) and n.args[0].id in self.pointer_maybe_null and n.args[0].id not in safe:
                            self.error(n, f"possibly-null pointer '{n.args[0].id}' dereferenced without a non-null check", True)
                        if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id in self.pointer_maybe_null and n.value.id not in safe:
                            self.error(n, f"possibly-null pointer '{n.value.id}' dereferenced without a non-null check", True)
                    if isinstance(stmt, ast.If):
                        name = self._nonnull_name(stmt.test)
                        walk(stmt.body, safe | ({name} if name else set()))
                        walk(stmt.orelse, safe)
                    elif isinstance(stmt, (ast.While, ast.For)): walk(stmt.body, safe)
            walk(fn.body)

    def visit_While(self, node: ast.While):
        self.visit(node.test)
        if node.orelse:
            self.error(node.orelse[0], "while-else is unsupported")
        for stmt in node.body: self.visit(stmt)

    def visit_Module(self, node: ast.Module):
        self.module_names = {stmt.target.id for stmt in node.body
                             if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)}
        for stmt in node.body: self.visit(stmt)

    def visit_With(self, node: ast.With):
        if len(node.items) != 1 or node.items[0].optional_vars is not None:
            self.error(node, "only a single 'with virtual_space(page_table):' item is supported")
        context = node.items[0].context_expr
        if not (isinstance(context, ast.Call) and isinstance(context.func, ast.Name) and context.func.id == "virtual_space" and len(context.args) == 1 and not context.keywords and isinstance(context.args[0], ast.Name)):
            self.error(node, "with only supports virtual_space(named_page_table)")
        self.visit(context.args[0])
        self.virtual_space_depth += 1
        for statement in node.body: self.visit(statement)
        self.virtual_space_depth -= 1

    def visit_ImportFrom(self, node: ast.ImportFrom):
        allowed = {"u8", "u16", "u32", "u64", "usize", "fn_ptr", "bool", "ptr", "Array", "packed", "align", "interrupt", "comptime", "volatile_read", "volatile_write", "asm", "cast", "addr_to_ptr", "inb", "outb", "lidt", "csrw", "csrr", "dataclass"}
        sdk_imports = {
            "vitrify.sdk.console": {"print"},
            "vitrify.sdk.memory": {"PageTable", "virtual_space"},
            "vitrify.sdk.interrupts": {"IRQ_TIMER", "on_interrupt"},
            "vitrify.sdk.gpio": {"Pin", "OUT", "IN", "RISCV64"},
        }
        valid_runtime = node.module == "vitrify" and all(alias.name in allowed and not alias.asname for alias in node.names)
        valid_sdk = node.module in sdk_imports and all(alias.name in sdk_imports[node.module] and not alias.asname for alias in node.names)
        if not (valid_runtime or valid_sdk):
            self.error(node, "only direct imports of Vitrify runtime symbols are supported")


def parse(source: str, filename: str = "<unknown>") -> ast.Module:
    return VitrifyParser(filename).parse(source)
