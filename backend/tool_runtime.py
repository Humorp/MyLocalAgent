# ========================================
# MyLocalAgent Tool Runtime
# ========================================

from concurrent.futures import (
    ThreadPoolExecutor,
    TimeoutError as FutureTimeoutError,
)

from backend.tools.registry import (
    execute_tool,
)


# ========================================
# 1. Tool Policy
# ========================================

# 每个 Tool 都可以拥有自己的运行策略。
#
# allowed:
#   当前 Agent 是否允许调用
#
# timeout:
#   最长允许执行多少秒
#
# risk:
#   工具风险等级，暂时用于记录。
#
TOOL_POLICIES = {

    "calculator": {
        "allowed": True,
        "timeout": 2,
        "risk": "low",
    },

    "read_file": {
        "allowed": True,
        "timeout": 5,
        "risk": "low",
    },

    "analyze_csv": {
        "allowed": True,
        "timeout": 10,
        "risk": "low",
    },
}


# ========================================
# 2. Thread Pool
# ========================================

# 最多同时允许 4 个 Tool 执行。
#
# 后面做并行 Tool Calling 时
# 也会继续使用这里。
_executor = ThreadPoolExecutor(
    max_workers=4
)


# ========================================
# 3. 获取 Tool Policy
# ========================================

def get_tool_policy(
    tool_name: str,
) -> dict:

    # 如果未来加入一个 Tool，
    # 但是忘了给它写 Policy，
    # 默认不允许执行。
    return TOOL_POLICIES.get(
        tool_name,
        {
            "allowed": False,
            "timeout": 5,
            "risk": "unknown",
        },
    )


# ========================================
# 4. 安全执行 Tool
# ========================================

def execute_tool_with_policy(
    tool_name: str,
    arguments: dict,
) -> dict:

    # ------------------------------------
    # A. 获取运行策略
    # ------------------------------------

    policy = get_tool_policy(
        tool_name
    )


    # ------------------------------------
    # B. 权限检查
    # ------------------------------------

    if not policy["allowed"]:

        return {
            "success": False,

            "error_type": (
                "permission_denied"
            ),

            "error": (
                f"工具 {tool_name} "
                "当前没有执行权限"
            ),
        }


    # ------------------------------------
    # C. 获取超时时间
    # ------------------------------------

    timeout_seconds = policy[
        "timeout"
    ]


    # ------------------------------------
    # D. 在线程池执行 Tool
    # ------------------------------------

    future = _executor.submit(
        execute_tool,
        tool_name,
        arguments,
    )


    try:

        # 最多等待 timeout_seconds 秒。
        result = future.result(
            timeout=timeout_seconds
        )

        return result


    # ------------------------------------
    # E. Tool Timeout
    # ------------------------------------

    except FutureTimeoutError:

        # 尝试取消任务。
        future.cancel()

        return {
            "success": False,

            "error_type": "timeout",

            "error": (
                f"工具 {tool_name} "
                f"执行超过 "
                f"{timeout_seconds} 秒"
            ),
        }


    # ------------------------------------
    # F. Runtime Error
    # ------------------------------------

    except Exception as e:

        return {
            "success": False,

            "error_type": (
                "runtime_error"
            ),

            "error": str(e),
        }