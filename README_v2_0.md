# MyLocalAgent v2.0 — Model Provider Abstraction

## 目标

v2.0 是 v1.x Agent Runtime 完成后的第一个模型运行层版本。

这一版**不会删除 Ollama**，而是先把业务代码与 Ollama 解耦：

```text
v1.12
Agent / Workflow / Multi-Agent / RAG / UI
        ↓
直接 requests.post(... Ollama API ...)
        ↓
Ollama

v2.0
Agent / Workflow / Multi-Agent / RAG / UI
        ↓
ModelProvider 统一接口
        ↓
Provider Factory
        ↓
OllamaProvider
        ↓
Ollama
```

因此 v2.0 的功能行为应与 v1.12 基本一致，但代码架构已经为 v2.1 的 `LlamaCppProvider` 做好准备。

## 新增目录

```text
backend/model_providers/
├─ __init__.py
├─ base.py
├─ factory.py
└─ ollama_provider.py
```

### `base.py`

定义所有模型后端必须实现的统一能力：

- `chat()`：非流式生成
- `stream_chat()`：流式生成
- `embed()`：Embedding
- `list_models()`：模型发现
- `health()`：健康检查

Agent 不再需要知道 `/api/chat`、`/api/embed` 或 Ollama JSON 协议。

### `ollama_provider.py`

把 v1.x 分散在各处的 Ollama HTTP 逻辑集中到一个文件中。

项目中模型相关的 `requests.post/get` 现在应只出现在这个 Provider 内部。

### `factory.py`

根据 `config/runtime.json` 创建 Provider：

```text
chat_provider = ollama
embedding_provider = ollama
```

v2.1 可以变成：

```text
chat_provider = llama_cpp
embedding_provider = ollama
```

这样聊天模型先绕过 Ollama，而 RAG Embedding 暂时仍由 Ollama 服务，降低迁移风险。

## 新配置结构

```json
{
  "model": {
    "chat_provider": "ollama",
    "embedding_provider": "ollama",
    "chat_model": "qwen38-agent:latest",
    "embedding_model": "qwen3-embedding:0.6b"
  },
  "providers": {
    "ollama": {
      "base_url": "http://127.0.0.1:11434",
      "connect_timeout_seconds": 10,
      "read_timeout_seconds": 600
    }
  }
}
```

## 修改范围

v2.0 已把以下路径改为 ModelProvider：

- 普通聊天
- 自研 Agent（非流式 / Streaming / Tool Calling）
- Workflow 生成节点
- Multi-Agent Planner / Worker / Reviewer
- RAG Embedding
- Runtime Health Check

MCP、Tool Runtime、SQLite、多会话、RAG Vector Store、Workflow 和 Multi-Agent 逻辑本身不变。

## 安装

本版没有新增 Python 依赖。

把升级包内容覆盖到：

```text
F:\AI\projects\MyLocalAgent
```

建议完整重启 Streamlit。

## 第一步：离线配置测试

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.runtime_smoke_test
```

预期：

```text
=== PASS: v2.0 Runtime + Provider config is ready ===
```

## 第二步：Model Provider 实机测试

确保 Ollama 正在运行，再执行：

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.model_provider_smoke_test
```

它会测试：

1. Provider 配置
2. Factory 创建 Provider
3. Ollama 模型发现 / Health
4. Embedding Provider
5. 非流式 Chat + Streaming Chat

预期：

```text
=== PASS: v2.0 Model Provider abstraction is ready ===
```

## 第三步：启动 UI

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

左侧 Runtime Diagnostics 会显示：

```text
chat_provider = ollama
embedding_provider = ollama
```

以及 Model Provider 状态。

## 建议验收

至少测试四条链路：

1. 普通聊天：问一个简单问题。
2. 自研 Agent：要求调用 calculator。
3. RAG：从已有知识库检索 DBSCAN。
4. Multi-Agent：运行上一版已经验证过的 RAG + CSV 混合任务。

如果这四条功能与 v1.12 一致，说明 Provider 抽象没有破坏上层 Runtime。

## v2.0 和“替代 Ollama”的关系

v2.0 **还没有替代 Ollama**。

它完成的是：

```text
业务代码 ─X→ Ollama API
业务代码 ─→ ModelProvider ─→ OllamaProvider ─→ Ollama
```

下一版 v2.1 才新增：

```text
ModelProvider
   ├─ OllamaProvider
   └─ LlamaCppProvider
          ↓
       GGUF Qwen
```

届时可以把：

```json
"chat_provider": "ollama"
```

改成：

```json
"chat_provider": "llama_cpp"
```

而 Agent、Workflow、Multi-Agent、Tool Calling、MCP、RAG 上层代码原则上不需要跟着重写。
