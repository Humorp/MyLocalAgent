# Architecture

```text
                         Streamlit UI
                              |
                     Conversation / SQLite
                              |
                         Agent Runtime
                              |
              +---------------+----------------+
              |               |                |
          ModelProvider   Tool Runtime     Workflow/Multi-Agent
              |               |
         Ollama(default)      +-- Native Tools
         llama.cpp(lab)       +-- RAG Tool
                              +-- Web Search / Browser
                              +-- MCP Tools
                                      |
                                MCP Client Manager
                                      |
                              Local / Remote Servers
```

## 核心分层

1. **Message Protocol**：统一 `system / user / assistant / tool` 消息以及 tool call/result。
2. **Model Provider**：Agent 不直接依赖具体推理服务；日常默认 Ollama，llama.cpp 保留作教学对照。
3. **Agent Runtime**：负责 Thought/Action/Observation 循环、并行工具、错误处理和 trace。
4. **Tool Runtime**：注册、Schema、参数校验、权限策略和实际执行。
5. **RAG**：文件/网页 → Chunk → Embedding → Vector Retrieval → Tool Result。
6. **MCP**：Host 内持久 MCP Client；本地 stdio 与远程 Streamable HTTP Server 均可接入。
7. **Workflow / Multi-Agent**：分别展示程序控制流程与 Planner/Worker/Reviewer 协作。
8. **Evaluation**：固定测试集、Tool Selection、Answer、Efficiency、LLM-as-a-Judge。
