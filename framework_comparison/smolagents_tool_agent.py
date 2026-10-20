"""v2.5 framework comparison: smolagents ToolCallingAgent.

Purpose: reimplement the simplest MyLocalAgent tool-calling task with a mature framework.
"""
from __future__ import annotations

import ast
import operator
from typing import Any

from smolagents import OpenAIModel, ToolCallingAgent, tool

from framework_comparison.common import model_settings


_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _safe_number(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _safe_number(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        return _BIN_OPS[type(node.op)](_safe_number(node.left), _safe_number(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_safe_number(node.operand))
    raise ValueError("Only basic arithmetic is allowed")


@tool
def calculator(expression: str) -> str:
    """Evaluate a basic arithmetic expression safely.

    Args:
        expression: Arithmetic expression containing only numbers, parentheses and + - * / % **.
    """
    tree = ast.parse(expression, mode="eval")
    result: Any = _safe_number(tree)
    return str(result)


def main() -> None:
    chat_model, _, base_url = model_settings()

    # Ollama exposes an OpenAI-compatible endpoint at /v1.
    model = OpenAIModel(
        model_id=chat_model,
        api_base=f"{base_url}/v1",
        api_key="ollama",
        temperature=0,
        max_tokens=800,
    )

    agent = ToolCallingAgent(
        tools=[calculator],
        model=model,
        max_steps=4,
        stream_outputs=False,
    )

    prompt = "必须调用 calculator 精确计算 13579 * 24681，只给出计算结果。"
    result = agent.run(prompt)

    print("=== smolagents ToolCallingAgent ===")
    print(result)


if __name__ == "__main__":
    main()
