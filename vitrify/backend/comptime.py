"""Small allowlisted evaluator for @comptime functions (no eval/exec/imports)."""
import ast
import copy

from ..frontend.types import VitrifyTypeError


class _Return(Exception):
    def __init__(self, value): self.value = value


class _Evaluator:
    BIN = {ast.Add: lambda a,b:a+b, ast.Sub: lambda a,b:a-b, ast.Mult: lambda a,b:a*b,
           ast.FloorDiv: lambda a,b:a//b, ast.Mod: lambda a,b:a%b, ast.BitAnd: lambda a,b:a&b,
           ast.BitOr: lambda a,b:a|b, ast.BitXor: lambda a,b:a^b, ast.RShift: lambda a,b:a>>b,
           ast.LShift: lambda a,b:a<<b}
    CMP = {ast.Eq: lambda a,b:a==b, ast.NotEq: lambda a,b:a!=b, ast.Lt: lambda a,b:a<b,
           ast.LtE: lambda a,b:a<=b, ast.Gt: lambda a,b:a>b, ast.GtE: lambda a,b:a>=b}
    def __init__(self, fn, filename): self.fn, self.filename = fn, filename
    def error(self, node): raise VitrifyTypeError("unsupported or unsafe operation in @comptime", self.filename, getattr(node,"lineno",1))
    def expr(self, n, env):
        if isinstance(n, ast.Constant): return n.value
        if isinstance(n, ast.Name):
            if n.id in env: return env[n.id]
            if n.id == "range": return range
            if n.id == "len": return len
            self.error(n)
        if isinstance(n, ast.BinOp) and type(n.op) in self.BIN: return self.BIN[type(n.op)](self.expr(n.left,env),self.expr(n.right,env))
        if isinstance(n, ast.UnaryOp):
            v=self.expr(n.operand,env)
            if isinstance(n.op,ast.USub): return -v
            if isinstance(n.op,ast.Invert): return ~v
            if isinstance(n.op,ast.Not): return not v
        if isinstance(n, ast.Compare) and len(n.ops)==1 and type(n.ops[0]) in self.CMP: return self.CMP[type(n.ops[0])](self.expr(n.left,env),self.expr(n.comparators[0],env))
        if isinstance(n, ast.Subscript): return self.expr(n.value,env)[self.expr(n.slice,env)]
        if isinstance(n, ast.Call) and isinstance(n.func,ast.Name) and n.func.id in {"range","len"}: return self.expr(n.func,env)(*(self.expr(a,env) for a in n.args))
        if isinstance(n, ast.Call) and isinstance(n.func,ast.Name) and n.func.id == "ord" and len(n.args)==1: return ord(self.expr(n.args[0],env))
        if isinstance(n, ast.List): return [self.expr(x,env) for x in n.elts]
        self.error(n)
    def block(self, stmts, env):
        for s in stmts:
            if isinstance(s,ast.Return): raise _Return(self.expr(s.value,env) if s.value else None)
            if isinstance(s,(ast.Assign,ast.AnnAssign)):
                value=self.expr(s.value,env)
                target=s.targets[0] if isinstance(s,ast.Assign) else s.target
                if isinstance(target,ast.Name): env[target.id]=value
                elif isinstance(target,ast.Subscript) and isinstance(target.value,ast.Name): env[target.value.id][self.expr(target.slice,env)]=value
                else: self.error(s)
            elif isinstance(s,ast.AugAssign) and isinstance(s.target,ast.Name):
                op=self.BIN.get(type(s.op))
                if not op: self.error(s)
                env[s.target.id]=op(env[s.target.id],self.expr(s.value,env))
            elif isinstance(s,ast.For) and isinstance(s.target,ast.Name):
                for value in self.expr(s.iter,env): env[s.target.id]=value; self.block(s.body,env)
            elif isinstance(s,ast.If): self.block(s.body if self.expr(s.test,env) else s.orelse,env)
            elif isinstance(s,ast.Expr) and isinstance(s.value,ast.Call) and isinstance(s.value.func,ast.Attribute) and s.value.func.attr=="append":
                obj=self.expr(s.value.func.value,env); obj.append(self.expr(s.value.args[0],env))
            elif isinstance(s,ast.Pass): pass
            else: self.error(s)
        return None
    def call(self, args):
        if len(args)!=len(self.fn.args.args): self.error(self.fn)
        env={a.arg:v for a,v in zip(self.fn.args.args,args)}
        try: self.block(self.fn.body,env)
        except _Return as ret: return ret.value
        self.error(self.fn)


def lower_comptime(tree: ast.Module, filename: str) -> ast.Module:
    tree=copy.deepcopy(tree)
    functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef) and any(isinstance(d,ast.Name) and d.id=="comptime" for d in n.decorator_list)}
    evaluators={name:_Evaluator(fn,filename) for name,fn in functions.items()}
    def resolve(n):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id in evaluators:
            args=[]
            for a in n.args:
                if isinstance(a,ast.Constant): args.append(a.value)
                else: raise VitrifyTypeError("@comptime arguments must be constants",filename,getattr(a,"lineno",1))
            value=evaluators[n.func.id].call(args)
            if isinstance(value,list): return ast.copy_location(ast.List(elts=[ast.Constant(v) for v in value],ctx=ast.Load()),n)
            return ast.copy_location(ast.Constant(value=value),n)
        return n
    for node in ast.walk(tree):
        for field, value in ast.iter_fields(node):
            if isinstance(value,list):
                for i,item in enumerate(value):
                    if isinstance(item,ast.AST): value[i]=resolve(item)
            elif isinstance(value,ast.AST): setattr(node,field,resolve(value))
    return tree
