import ast
import json

from ..frontend.types import VitrifyTypeError

_HEADERS = "#include <stdint.h>\n#include <stdbool.h>\n#include <stddef.h>"
_TYPE_MAP = {"u8": "uint8_t", "u16": "uint16_t", "u32": "uint32_t", "u64": "uint64_t", "usize": "size_t", "fn_ptr": "uintptr_t", "bool": "bool", "void": "void", "PageTable": "PageTable"}
_BINOPS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "/", ast.Mod: "%", ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^", ast.LShift: "<<", ast.RShift: ">>"}
_AUGOPS = {ast.Add: "+=", ast.Sub: "-=", ast.Mult: "*=", ast.Div: "/=", ast.Mod: "%=", ast.BitAnd: "&=", ast.BitOr: "|=", ast.BitXor: "^=", ast.LShift: "<<=", ast.RShift: ">>="}
_CMPS = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}


class CGenerator:
    def __init__(self, filename: str = "<unknown>", target: str | None = None):
        self.filename = str(filename)
        self.target = target
        self.lines: list[str] = []
        self.indent = 0
        self.scope_depth = 0
        self.symbol_types: dict[str, ast.AST] = {}
        self.sdk_console = False
        self.sdk_memory = False
        self.sdk_gpio = False
        self.sdk_interrupts = False
        self.interrupt_handlers: list[tuple[ast.FunctionDef, int]] = []

    def fail(self, node, message):
        raise VitrifyTypeError(message, self.filename, getattr(node, "lineno", 1))

    def type_name(self, annotation: ast.AST) -> str:
        if isinstance(annotation, ast.Name):
            if annotation.id in _TYPE_MAP: return _TYPE_MAP[annotation.id]
            return annotation.id
        if isinstance(annotation, ast.Subscript) and isinstance(annotation.value, ast.Name):
            if annotation.value.id == "ptr": return self.type_name(annotation.slice) + " *"
            if annotation.value.id == "Array" and isinstance(annotation.slice, ast.Tuple) and len(annotation.slice.elts) == 2:
                base = self.type_name(annotation.slice.elts[0])
                length = annotation.slice.elts[1]
                if not isinstance(length, ast.Constant) or not isinstance(length.value, int) or length.value <= 0:
                    self.fail(length, "Array length must be a positive integer literal")
                return base
        self.fail(annotation, "unsupported type annotation")

    def pointer_element(self, arg: ast.AST) -> str:
        ann = self.symbol_types.get(arg.id) if isinstance(arg, ast.Name) else None
        if isinstance(ann, ast.Subscript) and isinstance(ann.value, ast.Name) and ann.value.id == "ptr":
            return self.type_name(ann.slice)
        self.fail(arg, "MMIO address must have a statically typed ptr[T] annotation")

    @staticmethod
    def c_string(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    def asm_text(self, node: ast.Call) -> str:
        template = self.c_string(node.args[0].value)
        keywords = {kw.arg: kw.value for kw in node.keywords}
        outputs, inputs, clobbers = [], [], []
        for kwname, destination in (("outputs", outputs), ("inputs", inputs)):
            values = keywords.get(kwname)
            if values:
                for pair in values.elts:
                    destination.append(f"{self.c_string(pair.elts[0].value)}({self.expr(pair.elts[1])})")
        if keywords.get("clobbers"):
            clobbers = [self.c_string(item.value) for item in keywords["clobbers"].elts]
        groups = [", ".join(outputs), ", ".join(inputs), ", ".join(clobbers)]
        if not node.keywords:
            return f"__asm__ volatile({template})"
        return f"__asm__ volatile({template} : {groups[0]} : {groups[1]} : {groups[2]})"

    def expr(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            if node.id == "OUT": return "1"
            if node.id == "IN": return "0"
            if node.id == "IRQ_TIMER": return "32"
            if node.id == "RISCV64": return "true" if self.target == "riscv64" else "false"
            return node.id
        if isinstance(node, ast.Constant):
            if node.value is None: return "NULL"
            if isinstance(node.value, bool): return "true" if node.value else "false"
            if isinstance(node.value, int): return hex(node.value) if node.value >= 4096 else repr(node.value)
            if isinstance(node.value, float): return repr(node.value)
            if isinstance(node.value, str): return f"((uint8_t *){self.c_string(node.value)})"
            self.fail(node, "unsupported literal")
        if isinstance(node, ast.List):
            return "{" + ", ".join(f"0x{x.value:08x}U" if isinstance(x, ast.Constant) and isinstance(x.value, int) and x.value >= 0 else self.expr(x) for x in node.elts) + "}"
        if isinstance(node, ast.BinOp):
            op = _BINOPS.get(type(node.op))
            if not op: self.fail(node, "unsupported binary operator")
            return f"({self.expr(node.left)} {op} {self.expr(node.right)})"
        if isinstance(node, ast.UnaryOp):
            ops = {ast.USub: "-", ast.UAdd: "+", ast.Not: "!", ast.Invert: "~"}
            if type(node.op) not in ops: self.fail(node, "unsupported unary operator")
            return f"({ops[type(node.op)]}{self.expr(node.operand)})"
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1: self.fail(node, "chained comparisons are unsupported")
            op = _CMPS.get(type(node.ops[0]), "!=" if isinstance(node.ops[0], ast.IsNot) else ("==" if isinstance(node.ops[0], ast.Is) else None))
            if not op: self.fail(node, "unsupported comparison operator")
            return f"({self.expr(node.left)} {op} {self.expr(node.comparators[0])})"
        if isinstance(node, ast.BoolOp):
            op = " && " if isinstance(node.op, ast.And) else " || "
            return "(" + op.join(self.expr(v) for v in node.values) + ")"
        if isinstance(node, ast.Subscript):
            base, index = self.expr(node.value), self.expr(node.slice)
            if isinstance(node.value, ast.Name):
                ann = self.symbol_types.get(node.value.id)
                if isinstance(ann, ast.Subscript) and isinstance(ann.value, ast.Name) and ann.value.id == "Array" and isinstance(ann.slice, ast.Tuple) and isinstance(ann.slice.elts[1], ast.Constant):
                    length = ann.slice.elts[1].value
                    if not (isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, int)):
                        return f"({{ size_t _vitrify_idx = (size_t)({index}); if (_vitrify_idx >= {length}) {{ __builtin_trap(); }} {base}[_vitrify_idx]; }})"
            return f"{base}[{index}]"
        if isinstance(node, ast.Attribute):
            self.fail(node, "attribute values are only supported as direct SDK method calls")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"high", "low"} and isinstance(node.func.value, ast.Call) and isinstance(node.func.value.func, ast.Name) and node.func.value.func.id == "Pin":
                ctor = node.func.value
                if len(ctor.args) != 1 or not isinstance(ctor.args[0], ast.Constant) or not isinstance(ctor.args[0].value, int) or not 0 <= ctor.args[0].value < 32:
                    self.fail(node, "Pin requires a literal pin number from 0 to 31")
                if any(kw.arg != "mode" or not isinstance(kw.value, ast.Name) or kw.value.id != "OUT" for kw in ctor.keywords):
                    self.fail(node, "Pin.high/low requires mode=OUT")
                if node.args or node.keywords:
                    self.fail(node, "Pin.high/low take no arguments")
                pin = ctor.args[0].value
                mask = f"(1u << {pin})"
                op = "|=" if node.func.attr == "high" else "&= ~"
                return f"({{ volatile uint32_t *_gpio_en = (volatile uint32_t *)(uintptr_t)0x10012008; volatile uint32_t *_gpio_val = (volatile uint32_t *)(uintptr_t)0x1001200c; *_gpio_en |= {mask}; *_gpio_val {op} {mask}; }})"
            if node.func.attr == "map" and isinstance(node.func.value, ast.Name):
                if not self.sdk_memory or len(node.args) != 3 or node.keywords:
                    self.fail(node, "PageTable.map expects virt, phys and flags")
                return f"vitrify_map_page(&{node.func.value.id}, {', '.join(self.expr(a) for a in node.args)})"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name == "print" and self.sdk_console:
                if len(node.args) != 1 or node.keywords:
                    self.fail(node, "SDK print expects one string argument")
                return f"vitrify_sdk_print({self.expr(node.args[0])})"
            if name == "install_interrupts" and self.sdk_interrupts:
                return "vitrify_install_interrupts()"
            if name == "asm": return self.asm_text(node)
            if name == "len": return f"vitrify_strlen((const char *)({self.expr(node.args[0])}))"
            if name == "cast":
                destination = self.type_name(node.args[0])
                value = self.expr(node.args[1])
                if destination.endswith("*"):
                    return f"(({destination})(uintptr_t)({value}))"
                return f"(({destination})({value}))"
            if name == "addr_to_ptr":
                destination = self.type_name(node.args[0]) + " *"
                return f"(({destination})(uintptr_t)({self.expr(node.args[1])}))"
            if name == "volatile_read":
                base = self.pointer_element(node.args[0])
                return f"(*(volatile {base} *)({self.expr(node.args[0])}))"
            if name == "volatile_write":
                base = self.pointer_element(node.args[0])
                return f"(*(volatile {base} *)({self.expr(node.args[0])}) = {self.expr(node.args[1])})"
            if name == "inb":
                if self.target == "riscv64": self.fail(node, "inb is x86-only; use CSR operations on RISC-V")
                port = self.expr(node.args[0])
                return f'({{ uint8_t _v; __asm__ volatile("inb %1, %0" : "=a"(_v) : "Nd"((uint16_t)({port}))); _v; }})'
            if name == "outb":
                if self.target == "riscv64": self.fail(node, "outb is x86-only; use CSR operations on RISC-V")
                port, value = self.expr(node.args[0]), self.expr(node.args[1])
                return f'__asm__ volatile("outb %0, %1" : : "a"((uint8_t)({value})), "Nd"((uint16_t)({port})) : "memory")'
            if name == "lidt":
                if self.target == "riscv64": self.fail(node, "lidt is x86-only")
                return f'__asm__ volatile("lidt (%0)" : : "r"({self.expr(node.args[0])}) : "memory")'
            if name == "csrw":
                if self.target == "x86_64": self.fail(node, "csrw is RISC-V-only")
                if not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str): self.fail(node, "csrw requires a CSR name string")
                csr = node.args[0].value
                return f'__asm__ volatile("csrw {csr}, %0" : : "r"({self.expr(node.args[1])}) : "memory")'
            if name == "csrr":
                if self.target == "x86_64": self.fail(node, "csrr is RISC-V-only")
                if not isinstance(node.args[0], ast.Constant) or not isinstance(node.args[0].value, str): self.fail(node, "csrr requires a CSR name string")
                csr = node.args[0].value
                return f'({{ uintptr_t _v; __asm__ volatile("csrr %0, {csr}" : "=r"(_v)); _v; }})'
            return f"{name}({', '.join(self.expr(a) for a in node.args)})"
        self.fail(node, f"unsupported expression: {type(node).__name__}")

    def emit(self, text: str):
        self.lines.append("    " * self.indent + text)

    def emit_mapped(self, node: ast.AST, text: str):
        filename = self.filename.replace("\\", "\\\\").replace('"', '\\"')
        self.lines.append("    " * self.indent + f'#line {getattr(node, "lineno", 1)} "{filename}"')
        self.emit(text)

    def block(self, stmts):
        for stmt in stmts: self.statement(stmt)

    def function_declaration(self, fn: ast.FunctionDef, prototype: bool = False) -> str:
        is_interrupt = any((isinstance(d, ast.Name) and d.id == "interrupt") or (isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "on_interrupt") for d in fn.decorator_list)
        args_nodes = (*fn.args.posonlyargs, *fn.args.args)
        if is_interrupt and self.target == "riscv64" and args_nodes:
            self.fail(fn, "RISC-V machine interrupt handlers must not declare Python parameters")
        if is_interrupt and self.target == "x86_64":
            if len(args_nodes) > 1: self.fail(fn, "x86_64 interrupt handler accepts at most one frame parameter")
            args = f"struct vitrify_interrupt_frame *{args_nodes[0].arg}" if args_nodes else "struct vitrify_interrupt_frame *vitrify_frame"
            attr = " __attribute__((interrupt))"
        else:
            args = ", ".join(f"{self.type_name(a.annotation)} {a.arg}" for a in args_nodes) or "void"
            attr = " __attribute__((interrupt(\"machine\")))" if is_interrupt and self.target == "riscv64" else (" __attribute__((interrupt))" if is_interrupt else "")
        ret = "int" if fn.name == "main" else ("void" if is_interrupt else self.type_name(fn.returns))
        return f"{ret}{attr} {fn.name}({args})" + (";" if prototype else " {")

    def statement(self, node):
        if isinstance(node, ast.ImportFrom):
            return
        if isinstance(node, ast.AnnAssign):
            if not isinstance(node.target, ast.Name): self.fail(node, "only named variables may be declared")
            self.symbol_types[node.target.id] = node.annotation
            is_array = isinstance(node.annotation, ast.Subscript) and isinstance(node.annotation.value, ast.Name) and node.annotation.value.id == "Array"
            prefix = "static " if self.scope_depth == 0 else ""
            if is_array:
                item = node.annotation.slice
                if not isinstance(item, ast.Tuple) or len(item.elts) != 2 or not isinstance(item.elts[1], ast.Constant): self.fail(node.annotation, "invalid Array[T, N] annotation")
                t, n = self.type_name(item.elts[0]), item.elts[1].value
                qualifier = "const " if isinstance(node.value, ast.List) else ""
                text = f"{prefix}{qualifier}{t} {node.target.id}[{n}]" + (" = {0}" if node.value is None else f" = {self.expr(node.value)}") + ";"
            else:
                qualifier = ""
                text = f"{prefix}{qualifier}{self.type_name(node.annotation)} {node.target.id}" + (f" = {self.expr(node.value)}" if node.value else "") + ";"
            self.emit_mapped(node, text)
        elif isinstance(node, ast.Assign):
            if len(node.targets) != 1: self.fail(node, "chained assignments are unsupported")
            self.emit_mapped(node, f"{self.expr(node.targets[0])} = {self.expr(node.value)};")
        elif isinstance(node, ast.AugAssign):
            op = _AUGOPS.get(type(node.op))
            if not op: self.fail(node, "unsupported compound assignment operator")
            self.emit_mapped(node, f"{self.expr(node.target)} {op} {self.expr(node.value)};")
        elif isinstance(node, ast.With):
            context = node.items[0].context_expr
            page_table = context.args[0].id
            if not self.sdk_memory:
                self.fail(node, "virtual_space requires importing vitrify.sdk.memory")
            self.emit_mapped(node, "{")
            self.indent += 1
            if self.target == "x86_64":
                self.emit_mapped(node, "uintptr_t _vitrify_old_cr3; __asm__ volatile(\"mov %%cr3, %0\" : \"=r\"(_vitrify_old_cr3));")
                self.emit("uintptr_t _vitrify_new_cr3 = (uintptr_t)&" + page_table + ".pml4[0];")
                self.emit("__asm__ volatile(\"mov %0, %%cr3\" : : \"r\"(_vitrify_new_cr3) : \"memory\");")
            elif self.target == "riscv64":
                self.emit_mapped(node, "uintptr_t _vitrify_old_satp; __asm__ volatile(\"csrr %0, satp\" : \"=r\"(_vitrify_old_satp));")
                self.emit("uintptr_t _vitrify_new_satp = (8UL << 60) | (((uintptr_t)&" + page_table + ".root[0]) >> 12);")
                self.emit("__asm__ volatile(\"csrw satp, %0\" : : \"r\"(_vitrify_new_satp) : \"memory\"); __asm__ volatile(\"sfence.vma\" ::: \"memory\");")
            else:
                self.fail(node, "virtual_space requires a target architecture")
            self.indent += 1
            self.block(node.body)
            self.indent -= 1
            if self.target == "x86_64":
                self.emit_mapped(node, '__asm__ volatile("mov %0, %%cr3" : : "r"(_vitrify_old_cr3) : "memory");')
            else:
                self.emit_mapped(node, '__asm__ volatile("csrw satp, %0" : : "r"(_vitrify_old_satp) : "memory"); __asm__ volatile("sfence.vma" ::: "memory");')
            self.indent -= 1
            self.emit_mapped(node, "}")
        elif isinstance(node, ast.Return): self.emit_mapped(node, "return" + (f" {self.expr(node.value)}" if node.value else "") + ";")
        elif isinstance(node, ast.Pass): self.emit_mapped(node, ";")
        elif isinstance(node, ast.Expr): self.emit_mapped(node, self.expr(node.value) + ";")
        elif isinstance(node, ast.If):
            if isinstance(node.test, ast.Name) and node.test.id == "RISCV64" and self.target in {"x86_64", "riscv64"}:
                self.block(node.body if self.target == "riscv64" else node.orelse)
                return
            self.emit_mapped(node, f"if ({self.expr(node.test)}) {{"); self.indent += 1; self.block(node.body); self.indent -= 1
            if node.orelse:
                self.emit_mapped(node, "} else {"); self.indent += 1; self.block(node.orelse); self.indent -= 1
            self.emit_mapped(node, "}")
        elif isinstance(node, ast.While):
            self.emit_mapped(node, f"while ({self.expr(node.test)}) {{"); self.indent += 1; self.block(node.body); self.indent -= 1; self.emit_mapped(node, "}")
        elif isinstance(node, ast.FunctionDef):
            if any(isinstance(d, ast.Name) and d.id == "comptime" for d in node.decorator_list): return
            saved_types = self.symbol_types
            self.symbol_types = {**saved_types, **{a.arg: a.annotation for a in (*node.args.posonlyargs, *node.args.args)}}
            self.emit_mapped(node, self.function_declaration(node)); self.indent += 1; self.scope_depth += 1
            is_interrupt = any((isinstance(d, ast.Name) and d.id == "interrupt") or (isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "on_interrupt") for d in node.decorator_list)
            if is_interrupt and self.target == "x86_64":
                frame_name = node.args.args[0].arg if node.args.args else "vitrify_frame"
                self.emit(f"(void){frame_name};")
            self.block(node.body); self.scope_depth -= 1; self.indent -= 1; self.emit_mapped(node, "}")
            self.symbol_types = saved_types
        elif isinstance(node, ast.ClassDef): self.struct(node)
        else: self.fail(node, f"unsupported statement: {type(node).__name__}")

    def struct(self, node: ast.ClassDef):
        packed = any(isinstance(d, ast.Name) and d.id == "packed" for d in node.decorator_list)
        align = None
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "align": align = dec.args[0].value
        attrs = (["packed"] if packed else []) + ([f"aligned({align})"] if align else [])
        attr_text = f" __attribute__(({', '.join(attrs)}))" if attrs else ""
        self.emit_mapped(node, f"typedef struct{attr_text} {node.name} {{")
        self.indent += 1
        for field in node.body: self.emit_mapped(field, f"{self.type_name(field.annotation)} {field.target.id};")
        self.indent -= 1
        self.emit_mapped(node, f"}} {node.name};")

    def generate(self, tree: ast.Module) -> str:
        comptime_nodes = {id(child) for fn in tree.body if isinstance(fn, ast.FunctionDef) and any(isinstance(d, ast.Name) and d.id == "comptime" for d in fn.decorator_list) for child in ast.walk(fn)}
        needs_strlen = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "len" and id(n) not in comptime_nodes for n in ast.walk(tree))
        self.sdk_console = any(isinstance(n, ast.ImportFrom) and n.module == "vitrify.sdk.console" and any(a.name == "print" for a in n.names) for n in tree.body)
        self.sdk_memory = any(isinstance(n, ast.ImportFrom) and n.module == "vitrify.sdk.memory" and any(a.name in {"PageTable", "virtual_space"} for a in n.names) for n in tree.body)
        self.sdk_gpio = any(isinstance(n, ast.ImportFrom) and n.module == "vitrify.sdk.gpio" and any(a.name == "Pin" for a in n.names) for n in tree.body)
        self.sdk_interrupts = any(isinstance(n, ast.ImportFrom) and n.module == "vitrify.sdk.interrupts" and any(a.name in {"on_interrupt", "IRQ_TIMER"} for a in n.names) for n in tree.body)
        self.interrupt_handlers = []
        for fn in (n for n in tree.body if isinstance(n, ast.FunctionDef)):
            for dec in fn.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "on_interrupt":
                    self.interrupt_handlers.append((fn, 32))
        self.lines = [_HEADERS, ""]
        if self.sdk_memory:
            if self.target == "riscv64":
                self.lines.extend(["typedef struct __attribute__((aligned(4096))) vitrify_page_table {",
                    "    uint64_t root[512] __attribute__((aligned(4096)));",
                    "    uint64_t middle_pool[512][512] __attribute__((aligned(4096)));",
                    "    uint64_t leaf_pool[512][512] __attribute__((aligned(4096)));",
                    "    uint16_t middle_id[512], leaf_id[512][512]; uint16_t middle_count, leaf_count;",
                    "} PageTable;", ""])
            else:
                self.lines.extend(["typedef struct __attribute__((aligned(4096))) vitrify_page_table {",
                    "    uint64_t pml4[512] __attribute__((aligned(4096)));",
                    "    uint64_t pdpt_pool[512][512] __attribute__((aligned(4096)));",
                    "    uint64_t pd_pool[512][512] __attribute__((aligned(4096)));",
                    "    uint64_t pt_pool[512][512] __attribute__((aligned(4096)));",
                    "    uint16_t pdpt_id[512], pd_id[512][512], pt_id[512][512]; uint16_t pdpt_count, pd_count, pt_count;",
                    "} PageTable;", ""])
        if self.sdk_interrupts:
            if self.target == "x86_64":
                self.lines.extend(["struct __attribute__((packed)) vitrify_idt_gate { uint16_t off0, selector; uint8_t ist, type; uint16_t off1; uint32_t off2, zero; };",
                    "static struct vitrify_idt_gate vitrify_idt[256] __attribute__((aligned(16)));",
                    "static void vitrify_idt_set(unsigned n, uintptr_t h) { vitrify_idt[n].off0=(uint16_t)h; vitrify_idt[n].selector=8; vitrify_idt[n].ist=0; vitrify_idt[n].type=0x8e; vitrify_idt[n].off1=(uint16_t)(h>>16); vitrify_idt[n].off2=(uint32_t)(h>>32); vitrify_idt[n].zero=0; }",
                    "struct __attribute__((packed)) vitrify_idtr { uint16_t limit; uintptr_t base; };", ""])
            elif self.target == "riscv64":
                self.lines.extend(["static void vitrify_set_mtvec(uintptr_t h) { __asm__ volatile(\"csrw mtvec, %0\" : : \"r\"(h) : \"memory\"); }", ""])
        if self.sdk_console:
            if self.target == "x86_64":
                self.lines.extend([
                    "static inline void vitrify_serial_out(uint16_t port, uint8_t value) {",
                    '    __asm__ volatile("outb %0, %1" : : "a"(value), "Nd"(port) : "memory");',
                    "}",
                    "static void vitrify_sdk_print(const uint8_t *s) {",
                    "    static uint16_t column = 0;",
                    "    vitrify_serial_out(0x3f9, 0x00); vitrify_serial_out(0x3fb, 0x80);",
                    "    vitrify_serial_out(0x3f8, 0x03); vitrify_serial_out(0x3f9, 0x00);",
                    "    vitrify_serial_out(0x3fb, 0x03); vitrify_serial_out(0x3fa, 0xc7);",
                    "    vitrify_serial_out(0x3fc, 0x0b);",
                    "    volatile uint16_t *vga = (volatile uint16_t *)(uintptr_t)0xb8000;",
                    "    while (*s) { uint8_t c = *s++; vitrify_serial_out(0x3f8, c);",
                    "        if (c == '\\n') column = (uint16_t)(((column / 80) + 1) * 80);",
                    "        else { vga[column++] = (uint16_t)(0x0700 | c); }",
                    "    }",
                    "}", "",
                ])
            elif self.target == "riscv64":
                self.lines.extend([
                    "static void vitrify_sdk_print(const uint8_t *s) {",
                    "    volatile uint8_t *uart = (volatile uint8_t *)(uintptr_t)0x10000000;",
                    "    while (*s) { while ((uart[5] & 0x20u) == 0) {} uart[0] = *s++; }",
                    "}", "",
                ])
            else:
                self.fail(tree, "vitrify.sdk.console.print requires --target x86_64 or --target riscv64")
        if needs_strlen:
            self.lines.extend(["static size_t vitrify_strlen(const char *s) {", "    size_t n = 0;", "    while (s[n] != 0) ++n;", "    return n;", "}", ""])
        structs = [n for n in tree.body if isinstance(n, ast.ClassDef)]
        functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
        globals_ = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.ClassDef))]
        self.block(structs)
        if self.target == "x86_64" and any(any((isinstance(d, ast.Name) and d.id == "interrupt") or (isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "on_interrupt") for d in fn.decorator_list) for fn in functions):
            self.emit("struct vitrify_interrupt_frame;")
        # Prototypes permit global function-address initializers regardless of definition order.
        for fn in functions:
            if any(isinstance(d, ast.Name) and d.id == "comptime" for d in fn.decorator_list): continue
            self.emit_mapped(fn, self.function_declaration(fn, prototype=True))
        if self.sdk_interrupts and self.target == "x86_64":
            error_code_vectors = {8, 10, 11, 12, 13, 14, 17, 21, 29, 30}
            for vector in range(256):
                error_arg = ", uint64_t error_code" if vector in error_code_vectors else ""
                unused_error = " (void)error_code;" if vector in error_code_vectors else ""
                self.emit(f"static void __attribute__((interrupt)) vitrify_vector_{vector}(struct vitrify_interrupt_frame *frame{error_arg}) {{ (void)frame;{unused_error} for (;;) __asm__ volatile(\"cli; hlt\"); }}")
        if self.sdk_memory:
            self.emit("static void vitrify_map_page(PageTable *t, uintptr_t virt, uintptr_t phys, uint64_t flags) {")
            self.indent += 1
            self.emit("if ((virt | phys) & 0xfff) { for (;;) __asm__ volatile(\"\"); }")
            if self.target == "x86_64":
                self.emit("unsigned a=(virt>>39)&511,b=(virt>>30)&511,c=(virt>>21)&511,d=(virt>>12)&511; uint16_t p=t->pdpt_id[a];")
                self.emit("if(!p){if(t->pdpt_count==512){for(;;)__asm__ volatile(\"\");}p=++t->pdpt_count;t->pdpt_id[a]=p;t->pml4[a]=(uintptr_t)t->pdpt_pool[p-1][0]|3;}")
                self.emit("uint16_t q=t->pd_id[p-1][b]; if(!q){if(t->pd_count==512){for(;;)__asm__ volatile(\"\");}q=++t->pd_count;t->pd_id[p-1][b]=q;t->pdpt_pool[p-1][b]=(uintptr_t)t->pd_pool[q-1][0]|3;}")
                self.emit("uint16_t r=t->pt_id[q-1][c]; if(!r){if(t->pt_count==512){for(;;)__asm__ volatile(\"\");}r=++t->pt_count;t->pt_id[q-1][c]=r;t->pd_pool[q-1][c]=(uintptr_t)t->pt_pool[r-1][0]|3;}")
                self.emit("t->pt_pool[r-1][d]=(phys&~0xfffULL)|flags|3;")
            elif self.target == "riscv64":
                self.emit("unsigned a=(virt>>30)&511,b=(virt>>21)&511,c=(virt>>12)&511; uint16_t p=t->middle_id[a];")
                self.emit("if(!p){if(t->middle_count==512){for(;;)__asm__ volatile(\"\");}p=++t->middle_count;t->middle_id[a]=p;t->root[a]=(((uintptr_t)t->middle_pool[p-1][0]>>12)<<10)|1;}")
                self.emit("uint16_t q=t->leaf_id[p-1][b]; if(!q){if(t->leaf_count==512){for(;;)__asm__ volatile(\"\");}q=++t->leaf_count;t->leaf_id[p-1][b]=q;t->middle_pool[p-1][b]=(((uintptr_t)t->leaf_pool[q-1][0]>>12)<<10)|1;}")
                self.emit("t->leaf_pool[q-1][c]=((phys>>12)<<10)|flags|1;")
            else:
                self.emit("(void)t; (void)virt; (void)phys; (void)flags;")
            self.indent -= 1
            self.emit("}")
        if self.sdk_interrupts:
            self.emit("static void vitrify_install_interrupts(void) {")
            self.indent += 1
            if self.interrupt_handlers:
                handler_name = self.interrupt_handlers[0][0].name
                if self.target == "x86_64":
                    for vector in range(256):
                        self.emit(f"vitrify_idt_set({vector}, (uintptr_t)&vitrify_vector_{vector});")
                    self.emit(f"vitrify_idt_set(32, (uintptr_t)&{handler_name}); struct vitrify_idtr _idtr = {{ sizeof(vitrify_idt)-1, (uintptr_t)vitrify_idt }}; __asm__ volatile(\"lidt (%0)\" : : \"r\"(&_idtr) : \"memory\");")
                elif self.target == "riscv64":
                    self.emit(f"vitrify_set_mtvec((uintptr_t)&{handler_name});")
            self.indent -= 1
            self.emit("}")
        self.emit("")
        self.block(globals_)
        self.emit("")
        self.block(functions)
        return "\n".join(self.lines).rstrip() + "\n"


def generate(tree: ast.Module, filename: str = "<unknown>", target: str | None = None) -> str:
    from .comptime import lower_comptime
    return CGenerator(filename, target).generate(lower_comptime(tree, filename))
