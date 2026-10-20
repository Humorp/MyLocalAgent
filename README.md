# MyLocalAgent

一个从零搭建、用于学习 **AI Agent 完整技术栈** 的本地项目。项目以本地 Qwen + Ollama 为默认模型服务，通过亲手实现 Agent Loop、Tool Calling、MCP、RAG、Workflow、Multi-Agent、Web Agent 和 Evaluation，理解成熟 Agent 框架背后的真实工作机制。

> Status: **Learning project complete — v2.6-final**

## What it includes

- Streamlit 本地聊天 UI、多会话 SQLite 持久化
- `system / user / assistant / tool` Message Protocol
- 自研 Agent Loop、Tool Schema、参数校验、权限与并行 Tool Calling
- 本地/远程 MCP：stdio + Streamable HTTP + Credentials + Persistent Client
- Local RAG：Chunk、Embedding、SQLite Vector Retrieval
- Web Search / Browser 与 Web → RAG 知识沉淀
- Workflow / State Machine
- Planner / Worker / Reviewer Multi-Agent
- Model Provider abstraction：Ollama 默认，llama.cpp 实验后端
- Trace / JSONL logs / Health Check
- Agent Evaluation / Regression Benchmark / optional LLM-as-a-Judge
- smolagents / LlamaIndex / LangGraph 框架对照实验

## Quick start

前提：Python 3.12、Ollama，以及本地模型 `qwen38-agent:latest`；RAG 还需要 `qwen3-embedding:0.6b`。

```powershell
# 安装核心 Python 依赖（推荐 uv）
uv pip install --python <your-python.exe> -r requirements-core.txt

# 启动
powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1
```

默认 Web/MCP/RAG 相关功能需要各自依赖或配置就绪。不要把 `.env`、SQLite 数据库、日志、模型权重或 API Key 提交到 GitHub。

## Graduation

```powershell
# 离线结构检查 + core benchmark
powershell -ExecutionPolicy Bypass -File .\scripts\run_graduation.ps1

# 完整 RAG + Web + MCP 毕业测试
powershell -ExecutionPolicy Bypass -File .\scripts\run_graduation.ps1 -Full
```

## Framework comparison

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_framework_demos.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\run_framework_demos.ps1
```

框架对照的目的不是把主项目重写一遍，而是将自己手写过的核心概念映射到成熟抽象：

- smolagents → Agent Loop / JSON Tool Calling
- LlamaIndex → RAG / Index / Retriever / QueryEngine
- LangGraph → State / Node / Edge / Conditional Routing

详见 `docs/FRAMEWORK_COMPARISON.md`。

## Architecture

详见 `docs/ARCHITECTURE.md`；学习过程见 `docs/LEARNING_MAP.md`；评测说明见 `docs/BENCHMARK_GUIDE.md`。

## Prepare a public GitHub copy

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\export_github_release.ps1
```

脚本会生成一个去掉日志、数据库、上传文件、模型权重和 `.env` 的 `MyLocalAgent_GitHub` 目录。**发布前仍应人工检查一次**，尤其是 `config/` 与任何自定义脚本里是否残留密钥、个人路径或私有文件。

## Project boundary

这个项目的目标是理解和练习 Agent Engineering，而不是重写 LLM inference engine。Ollama 继续作为默认生产/日常模型服务；llama.cpp 分支保留用于理解 Provider、GGUF、chat template 与底层推理边界。

## License

MIT. See `LICENSE`.
