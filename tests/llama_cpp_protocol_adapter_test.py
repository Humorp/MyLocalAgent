from backend.model_providers.llama_cpp_provider import (
    _parse_textual_tool_calls,
    _split_reasoning_text,
)


def main():
    print('=== MyLocalAgent v2.1.1 llama.cpp protocol adapter test ===')

    reasoning, visible = _split_reasoning_text(
        'We need to calculate it carefully.</think>最终回答'
    )
    assert 'calculate' in reasoning
    assert visible == '最终回答'
    print('[1/3] PASS: reasoning/content split')

    cleaned, calls = _parse_textual_tool_calls(
        '<tool_call><function=calculator>'
        '<parameter=expression>13579 * 24681</parameter>'
        '</function></tool_call>'
    )
    assert cleaned == ''
    assert len(calls) == 1
    assert calls[0]['function']['name'] == 'calculator'
    assert calls[0]['function']['arguments']['expression'] == '13579 * 24681'
    print('[2/3] PASS: Qwen XML-ish tool-call adapter')

    cleaned, calls = _parse_textual_tool_calls(
        '<tool_call>{"name":"calculator","arguments":{"expression":"1+1"}}</tool_call>'
    )
    assert cleaned == ''
    assert calls[0]['function']['arguments']['expression'] == '1+1'
    print('[3/3] PASS: JSON tool-call adapter')

    print('=== PASS: v2.1.1 protocol compatibility fix is ready ===')


if __name__ == '__main__':
    main()
