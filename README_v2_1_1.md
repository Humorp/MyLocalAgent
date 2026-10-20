# MyLocalAgent v2.1.1 — Direct llama.cpp compatibility hotfix

This is a small closing patch for the experimental direct llama.cpp branch before the project returns to Ollama as the default chat provider.

## Fixes

1. **Default chat provider returns to Ollama**
   - `config/runtime.json`: `chat_provider = ollama`
   - Direct llama.cpp remains available for comparison by setting `MYLOCALAGENT_CHAT_PROVIDER=llama_cpp` or editing runtime config.

2. **Cold-start UX**
   - When Direct llama.cpp is selected and the GGUF is not loaded yet, Streamlit shows an explicit model-loading status.
   - The UI tells the user not to submit the same message repeatedly during the first model load.

3. **Duplicate user-message guard**
   - If the previous turn ended with the exact same pending user message, the next rerun resumes that turn instead of inserting the user message a second time.

4. **Reasoning leakage filter**
   - Handles GGUF/chat-template output where reasoning is mixed into `content` and terminated by `</think>`.
   - Thinking is only surfaced as a `thinking` event when thinking mode is enabled.

5. **Textual tool-call compatibility adapter**
   - Some Qwen GGUF templates emit text such as:
     `<tool_call><function=calculator><parameter=expression>1+1</parameter></function></tool_call>`
   - v2.1.1 converts this back into MyLocalAgent's canonical structured `tool_calls`, so the Agent Runtime can actually execute the tool.

## Test

```powershell
cd "F:\AI\projects\MyLocalAgent"
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.llama_cpp_protocol_adapter_test
```

For daily development, keep Ollama as the default provider. Direct llama.cpp is retained as a teaching/comparison backend.
