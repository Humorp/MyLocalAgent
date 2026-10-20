import os
import requests
import time
LANGFLOW_URL = "http://127.0.0.1:7860"

FLOW_ID = "27282503-eb2c-418c-ad48-d542a614e12f"


def ask_agent(
    message: str,
    session_id: str,
) -> str:
    api_key = os.environ.get(
        "LANGFLOW_API_KEY"
    )
    if not api_key:
        raise RuntimeError(
            "没有找到 LANGFLOW_API_KEY"
        )
    url = (
        f"{LANGFLOW_URL}/api/v1/run/"
        f"{FLOW_ID}"
    )

    headers = {
        "Content-Type": "application/json",
        "x-api-key": api_key,
    }

    payload = {
        "input_value": message,
        "input_type": "chat",
        "output_type": "chat",
        "session_id": session_id,
    }

    response = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=600,
    )
    response.raise_for_status()

    data = response.json()

    try:
        reply = (
            data["outputs"][0]
            ["outputs"][0]
            ["results"]
            ["message"]
            ["text"]
        )

    except (KeyError, IndexError, TypeError):

        raise RuntimeError(
            f"无法解析 Langflow 返回结果：{data}"
        )

    return reply


def get_latest_trace(session_id: str):
    """
    获取当前会话最近一次 Langflow Trace。
    """

    api_key = os.environ.get(
        "LANGFLOW_API_KEY"
    )

    url = (
        f"{LANGFLOW_URL}/api/v1/monitor/traces"
    )

    headers = {
        "accept": "application/json",
        "x-api-key": api_key,
    }

    params = {
        "flow_id": FLOW_ID,
        "session_id": session_id,
        "page": 1,
        "size": 10,
    }

    response = requests.get(
        url,
        headers=headers,
        params=params,
        timeout=30,
    )

    response.raise_for_status()

    data = response.json()

    traces = data.get(
        "traces",
        []
    )

    if not traces:
        return None

    traces.sort(
        key=lambda trace: trace.get(
            "startTime",
            ""
        ),
        reverse=True,
    )

    trace_id = traces[0]["id"]

    detail_url = (
        f"{LANGFLOW_URL}"
        f"/api/v1/monitor/traces/"
        f"{trace_id}"
    )

    response = requests.get(
        detail_url,
        headers=headers,
        timeout=30,
    )

    response.raise_for_status()

    return response.json()

def flatten_spans(spans):
    """
    把 Langflow 的树状 span 结构展开成普通列表。
    """

    result = []

    for span in spans:

        result.append(span)

        children = span.get(
            "children",
            []
        )

        if children:

            result.extend(
                flatten_spans(children)
            )

    return result

def extract_tool_events(trace):
    """
    从 Langflow Trace 中提取 Tool 调用记录。
    """

    if not trace:
        return []

    spans = flatten_spans(
        trace.get("spans", [])
    )

    tool_events = []

    for span in spans:

        span_type = str(
            span.get("type", "")
        ).lower()

        if span_type != "tool":
            continue

        tool_events.append(
            {
                "name": span.get(
                    "name",
                    "Unknown Tool"
                ),

                "status": span.get(
                    "status",
                    ""
                ),

                "latency_ms": span.get(
                    "latencyMs",
                    0
                ),

                "inputs": span.get(
                    "inputs",
                    {}
                ),

                "outputs": span.get(
                    "outputs",
                    {}
                ),
            }
        )

    return tool_events

def ask_agent_with_trace(
    message: str,
    session_id: str,
):

    reply = ask_agent(
        message,
        session_id,
    )

    trace = None

    for _ in range(4):

        time.sleep(0.3)

        trace = get_latest_trace(
            session_id
        )

        if trace:
            break

    tool_events = extract_tool_events(
        trace
    )

    return {
        "reply": reply,
        "tools": tool_events,
    }
