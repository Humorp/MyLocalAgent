# MyLocalAgent v2.1 — Direct llama.cpp + Message Protocol

## 目标

这一版第一次让 `chat_provider = llama_cpp`，直接通过 `llama-cpp-python` 加载 GGUF，绕过 Ollama `/api/chat`。

为了避免重复占用磁盘，默认 `model_path = auto_ollama`：程序读取 Ollama manifest，找到 `qwen38-agent:latest` 对应的 GGUF model blob，然后让 llama.cpp 直接加载同一个 blob。

RAG 的 embedding 暂时仍使用 Ollama：

```text
Chat / Agent / Workflow / Multi-Agent
                 ↓
          LlamaCppProvider
                 ↓
         llama-cpp-python
                 ↓
          GGUF + RTX 4090

RAG Embedding
                 ↓
          OllamaProvider
                 ↓
      qwen3-embedding:0.6b
```

## 新增：内部消息协议

`backend/message_protocol.py` 定义 MyLocalAgent 自己的 canonical protocol：

```python
{"role": "system", "content": "..."}
{"role": "user", "content": "..."}
{"role": "assistant", "content": "..."}
```

工具调用：

```python
{
  "role": "assistant",
  "content": "",
  "tool_calls": [
    {
      "id": "call_xxx",
      "type": "function",
      "function": {
        "name": "calculator",
        "arguments": {"expression": "1+1"}
      }
    }
  ]
}
```

工具结果：

```python
{
  "role": "tool",
  "name": "calculator",
  "tool_call_id": "call_xxx",
  "content": "{...}"
}
```

Provider Adapter 再负责把内部协议转换成 Ollama / OpenAI-compatible / llama.cpp 所需要的具体形式。

## 安装 llama-cpp-python CUDA 版

```powershell
powershell -ExecutionPolicy Bypass -File ".\scripts\install_llama_cpp_cuda.ps1"
```

项目默认用 cu132 预编译 wheel。NVIDIA 驱动支持更高 CUDA runtime 时通常可以运行较低版本 CUDA wheel。

## 先确认 Ollama GGUF blob 可以复用

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.llama_cpp_path_test
```

如果不想复用 Ollama blob，也可以指定真实 GGUF：

```powershell
$env:MYLOCALAGENT_GGUF_PATH="F:\AI\models\your-model.Q4_K_M.gguf"
```

## 测试消息协议

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.message_protocol_smoke_test
```

## Direct Provider 实机测试

注意：这一步会直接把 27B GGUF 加载进 GPU/内存。

如果 Ollama 此时也加载了同一个 27B 模型，建议先：

```powershell
ollama stop qwen38-agent
```

然后：

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.llama_cpp_provider_smoke_test
```

## 启动 Streamlit

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

此时聊天主模型由 llama.cpp 直接加载；Ollama 只需要在使用 RAG Embedding 时运行。

## 重要限制

`llama-cpp-python` 的工具调用效果依赖 GGUF 内嵌 chat template / handler 是否正确支持该模型的 tool-call 格式。普通聊天是最先验收的；随后再测试 calculator Agent。如果当前 GGUF 模板无法被 `llama-cpp-python` 高层 API 正确解析，下一小步会改为 llama.cpp 官方 `llama-server --jinja` 适配，而不是退回 Ollama。
