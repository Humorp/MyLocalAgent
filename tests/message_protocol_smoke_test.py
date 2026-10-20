from backend.message_protocol import (
    make_assistant_message,
    make_tool_message,
    make_user_message,
    normalize_tool_call,
    to_openai_messages,
)


def main():
    print("=== v2.1 Message Protocol smoke test ===")

    call = normalize_tool_call(
        {
            "function": {
                "name": "calculator",
                "arguments": {
                    "expression": "1+1"
                },
            }
        }
    )

    messages = [
        make_user_message("计算 1+1"),
        make_assistant_message(
            tool_calls=[call]
        ),
        make_tool_message(
            "calculator",
            {"success": True, "result": 2},
            tool_call_id=call["id"],
        ),
    ]

    openai_messages = to_openai_messages(
        messages
    )

    assert openai_messages[0]["role"] == "user"
    assert openai_messages[1]["role"] == "assistant"
    assert openai_messages[1]["tool_calls"][0]["id"] == call["id"]
    assert openai_messages[2]["role"] == "tool"
    assert openai_messages[2]["tool_call_id"] == call["id"]

    print("PASS: canonical user/assistant/tool protocol")
    print("tool_call_id =", call["id"])
    print("=== PASS ===")


if __name__ == "__main__":
    main()
