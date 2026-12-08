"""Safe evaluator for Val expressions like "@dev.x + 2*$wall" (see CALIPER_02 §6.1)."""

import ast
import math
import re

# $name params, @dev.x/@dev.y/@dev.z and @clear; everything else must be plain arithmetic
_REF = re.compile(r"\$([a-z_]+)|@dev\.([xyz])|@clear")
_MAX_LEN = 200
_FUNCS = {"min": min, "max": max}
_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
}


class ExprError(ValueError):
    pass


def eval_val(
    val: float | str,
    params: dict[str, float],
    dev: tuple[float, float, float] | None,
    clear: float,
) -> float:
    # dev is None for a part that fits no device: @dev.x/y/z then have no value
    if isinstance(val, bool):
        raise ExprError(f"not a number: {val!r}")
    if isinstance(val, (int, float)):
        return _finite(float(val), repr(val))
    if not isinstance(val, str):
        raise ExprError(f"not a number or expression: {val!r}")
    if len(val) > _MAX_LEN:
        raise ExprError(f"expression longer than {_MAX_LEN} characters: {val[:40]!r}...")

    # swap each $/@ reference for a placeholder name that can't occur in the text itself,
    # so ast can parse it and nothing the model wrote can pose as a reference
    tag = "_ref"
    while tag in val:
        tag += "_"
    values: dict[str, float] = {}
    shown: dict[str, str] = {}

    def swap(m: re.Match) -> str:
        name = f"{tag}{len(values)}_"
        param, axis = m.group(1), m.group(2)
        if param is not None:
            if param not in params:
                raise ExprError(f"unknown param ${param} in {val!r}")
            values[name] = float(params[param])
        elif axis is not None:
            if dev is None:
                raise ExprError(f"no device in this request, so @dev.{axis} has no value (in {val!r})")
            values[name] = float(dev["xyz".index(axis)])
        else:
            values[name] = float(clear)
        shown[name] = m.group(0)
        return name

    text = _REF.sub(swap, val)
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError) as e:
        raise ExprError(f"cannot parse {val!r}: {e.msg if isinstance(e, SyntaxError) else e}") from None

    def unswap(src: str) -> str:
        for name, original in shown.items():
            src = src.replace(name, original)
        return src

    def bad(node: ast.AST, why: str) -> ExprError:
        seg = ast.get_source_segment(text.strip(), node) or type(node).__name__
        return ExprError(f"{why} {unswap(seg)!r} in {val!r}")

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise bad(node, "not allowed:")
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in values:
                return values[node.id]
            raise bad(node, "unknown name")
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = walk(node.left), walk(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise bad(node, "division by zero:")
            return _BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS
            and node.args
            and not node.keywords
            and not any(isinstance(a, ast.Starred) for a in node.args)
        ):
            return _FUNCS[node.func.id](walk(a) for a in node.args)
        raise bad(node, "not allowed:")

    return _finite(walk(tree), val)


def _finite(x: float, src: str) -> float:
    if not math.isfinite(x):
        raise ExprError(f"{src} is not a finite number")
    return x
