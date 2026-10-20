import ast
import operator


# ========================================
# 允许使用的数学运算
# ========================================

BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


UNARY_OPERATORS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


# ========================================
# 递归计算表达式
# ========================================

def _evaluate_node(node):

    # 普通数字，例如：
    # 123
    # 3.14
    if isinstance(node, ast.Constant):

        if isinstance(
            node.value,
            (int, float),
        ):
            return node.value

        raise ValueError(
            "表达式中包含不支持的常量"
        )


    # 二元运算，例如：
    #
    # 1 + 2
    # 3 * 4
    if isinstance(node, ast.BinOp):

        operator_type = type(
            node.op
        )

        if operator_type not in BINARY_OPERATORS:
            raise ValueError(
                "不支持该数学运算"
            )

        left = _evaluate_node(
            node.left
        )

        right = _evaluate_node(
            node.right
        )

        operation = BINARY_OPERATORS[
            operator_type
        ]

        return operation(
            left,
            right,
        )


    # 一元运算，例如：
    #
    # -5
    # +8
    if isinstance(node, ast.UnaryOp):

        operator_type = type(
            node.op
        )

        if operator_type not in UNARY_OPERATORS:
            raise ValueError(
                "不支持该一元运算"
            )

        value = _evaluate_node(
            node.operand
        )

        operation = UNARY_OPERATORS[
            operator_type
        ]

        return operation(value)


    raise ValueError(
        "表达式中存在不允许的内容"
    )


# ========================================
# Agent真正调用的函数
# ========================================

def calculator(
    expression: str,
) -> dict:

    try:

        expression_tree = ast.parse(
            expression,
            mode="eval",
        )

        result = _evaluate_node(
            expression_tree.body
        )

        return {
            "success": True,
            "expression": expression,
            "result": result,
        }

    except Exception as e:

        return {
            "success": False,
            "expression": expression,
            "error": str(e),
        }