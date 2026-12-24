"""Safe arithmetic calculator built-in tool (no eval/exec)."""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.tools.schemas import ToolPermission

MAX_EXPRESSION_LENGTH = 200
MAX_AST_NODES = 64
MAX_ABS_NUMBER = 1e15

_BINARY_OPS: dict[type[ast.operator], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
}

_UNARY_OPS: dict[type[ast.unaryop], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class CalculatorArgs(BaseModel):
    """Strict input schema for the calculator tool."""

    model_config = ConfigDict(extra="forbid")

    expression: str = Field(
        min_length=1,
        max_length=MAX_EXPRESSION_LENGTH,
        description=(
            "Arithmetic expression using numbers, parentheses, and operators +, -, *, /, %."
        ),
    )

    @field_validator("expression")
    @classmethod
    def strip_expression(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Expression cannot be empty")
        return cleaned


def _check_number_bounds(value: int | float) -> float:
    if isinstance(value, bool):
        raise ValueError("Boolean values are not allowed in arithmetic expressions")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError("Expression resulted in a non-finite number")
    if abs(numeric) > MAX_ABS_NUMBER:
        raise ValueError("Number exceeds maximum allowed magnitude")
    return numeric


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant):
        if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
            raise ValueError("Only numeric literals are supported")
        return _check_number_bounds(node.value)

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError("Unsupported unary operator")
        return _check_number_bounds(op_fn(_eval_node(node.operand)))

    if isinstance(node, ast.BinOp):
        op_fn = _BINARY_OPS.get(type(node.op))
        if op_fn is None:
            raise ValueError("Unsupported binary operator")
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if type(node.op) in (ast.Div, ast.Mod) and right == 0.0:
            raise ValueError("Division by zero is not allowed")
        return _check_number_bounds(op_fn(left, right))

    raise ValueError("Unsupported syntax in arithmetic expression")


def evaluate_arithmetic(expression: str) -> int | float:
    """Safely evaluate a bounded arithmetic expression using Python's AST module."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Invalid arithmetic expression syntax") from exc

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > MAX_AST_NODES:
        raise ValueError("Expression is too complex")

    result = _eval_node(tree.body)
    if result.is_integer():
        return int(result)
    return round(result, 12)


class CalculatorTool:
    """Read-only arithmetic evaluation tool."""

    name = "calculator"
    description = (
        "Safely evaluate an arithmetic expression supporting +, -, *, /, %, and parentheses."
    )
    permission: ToolPermission = "read_only"
    timeout_seconds = 2.0
    args_model = CalculatorArgs

    async def execute(self, args: BaseModel) -> dict[str, Any]:
        validated = CalculatorArgs.model_validate(args)
        result = evaluate_arithmetic(validated.expression)
        return {
            "expression": validated.expression,
            "result": result,
        }
