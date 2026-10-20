from backend.tools.calculator import (
    calculator,
)

from backend.tools.file_reader import (
    read_file,
)

from backend.tools.csv_analyzer import (
    analyze_csv,
)


# ========================================
# 1. Python工具注册表
# ========================================

TOOL_REGISTRY = {

    "calculator": calculator,

    "read_file": read_file,

    "analyze_csv": analyze_csv,
}


# ========================================
# 2. 提供给LLM看的Tool Schema
# ========================================

TOOL_SCHEMAS = [

    {
        "type": "function",

        "function": {

            "name": "calculator",

            "description": (
                "Perform exact arithmetic "
                "calculations. Use this tool "
                "when precise mathematical "
                "calculation is required."
            ),

            "parameters": {

                "type": "object",

                "properties": {

                    "expression": {

                        "type": "string",

                        "description": (
                            "Mathematical expression, "
                            "for example: "
                            "13579 * 24681"
                        ),
                    }
                },

                "required": [
                    "expression"
                ],
            },
        },
    },


    {
        "type": "function",

        "function": {

            "name": "read_file",

            "description": (
                "Read the contents of a local "
                "TXT or Markdown file from the "
                "knowledge directory."
            ),

            "parameters": {

                "type": "object",

                "properties": {

                    "relative_path": {

                        "type": "string",

                        "description": (
                            "Path relative to the "
                            "knowledge directory."
                        ),
                    }
                },

                "required": [
                    "relative_path"
                ],
            },
        },
    },


    {
        "type": "function",

        "function": {

            "name": "analyze_csv",

            "description": (
                "Analyze a CSV file and return "
                "row count, columns, data types, "
                "missing values, preview and "
                "numeric statistics."
            ),

            "parameters": {

                "type": "object",

                "properties": {

                    "relative_path": {

                        "type": "string",

                        "description": (
                            "CSV path relative to "
                            "the knowledge directory."
                        ),
                    }
                },

                "required": [
                    "relative_path"
                ],
            },
        },
    },
]


def get_tool_schema(
    tool_name: str,
):

    for schema in TOOL_SCHEMAS:

        function_schema = schema.get(
            "function",
            {},
        )

        if (
            function_schema.get("name")
            == tool_name
        ):
            return function_schema

    return None


def validate_tool_arguments(
    tool_name: str,
    arguments: dict,
) -> dict:

    schema = get_tool_schema(
        tool_name
    )


    if schema is None:

        return {
            "valid": False,
            "error": (
                f"找不到工具 Schema："
                f"{tool_name}"
            ),
        }


    # 参数必须是字典
    if not isinstance(
        arguments,
        dict,
    ):

        return {
            "valid": False,
            "error": (
                "工具参数必须是对象 / 字典"
            ),
        }


    parameters = schema.get(
        "parameters",
        {},
    )


    properties = parameters.get(
        "properties",
        {},
    )


    required = parameters.get(
        "required",
        [],
    )


    # =============================
    # 检查必填参数
    # =============================

    for parameter_name in required:

        if parameter_name not in arguments:

            return {
                "valid": False,
                "error": (
                    f"缺少必填参数："
                    f"{parameter_name}"
                ),
            }


    # =============================
    # 检查未知参数
    # =============================

    for parameter_name in arguments:

        if parameter_name not in properties:

            return {
                "valid": False,
                "error": (
                    f"未知参数："
                    f"{parameter_name}"
                ),
            }


    # =============================
    # 基础类型检查
    # =============================

    type_map = {
        "string": str,
        "integer": int,
        "number": (
            int,
            float,
        ),
        "boolean": bool,
        "object": dict,
        "array": list,
    }


    for (
        parameter_name,
        value,
    ) in arguments.items():


        parameter_schema = properties.get(
            parameter_name,
            {},
        )


        expected_type_name = (
            parameter_schema.get(
                "type"
            )
        )


        expected_python_type = (
            type_map.get(
                expected_type_name
            )
        )


        if (
            expected_python_type
            is not None
            and not isinstance(
                value,
                expected_python_type,
            )
        ):

            return {
                "valid": False,
                "error": (
                    f"参数 {parameter_name} "
                    f"类型错误，"
                    f"要求 {expected_type_name}"
                ),
            }


    return {
        "valid": True,
        "error": None,
    }


# ========================================
# 3. 统一执行工具
# ========================================

def execute_tool(
    tool_name: str,
    arguments: dict,
) -> dict:

    tool_function = (
        TOOL_REGISTRY.get(
            tool_name
        )
    )


    if tool_function is None:

        return {
            "success": False,
            "error": (
                f"未知工具："
                f"{tool_name}"
            ),
        }

    validation = validate_tool_arguments(
            tool_name,
            arguments,
        )


    if not validation["valid"]:

        return {
            "success": False,

            "error_type": (
                "validation_error"
            ),

            "error": (
                validation["error"]
            ),
        }


    try:

        result = tool_function(
            **arguments
        )

        return result


    except TypeError as e:

        return {
            "success": False,

            "error_type": (
                "argument_error"
            ),

            "error": str(e),
        }

    except Exception as e:

        return {
            "success": False,

            "error_type": (
                "execution_error"
            ),

            "error": str(e),
        }