# Graduation Benchmark Guide

## 两级毕业验收

### 1. `graduation_core`

不依赖网络、RAG 或 MCP，主要检测：
- 精确 Tool Calling
- 多 Tool 并行
- 不该调用工具时是否克制
- 多种算术表达式下的参数生成与结果整合

建议把这套作为每次修改 Agent Prompt/Runtime 后的回归基线。

### 2. `graduation_all`

覆盖 Core + RAG + Web + MCP。运行前：
1. 保证 Ollama 与模型可用。
2. 执行 `python scripts/prepare_graduation_rag.py`。
3. 保证 Web 可访问。
4. 保证 demo 与 filesystem MCP 已启用。

然后运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_graduation.ps1 -Full
```

如果要启用 LLM-as-a-Judge：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run_graduation.ps1 -Full -Judge
```

## 将报告写进 GitHub

评测 JSON 位于 `data/evaluations/`。选择一份报告后：

```powershell
python scripts\export_benchmark_markdown.py data\evaluations\eval_xxx.json --output docs\BENCHMARK.md
```

GitHub 仓库建议只提交 `docs/BENCHMARK.md`，不要提交包含运行细节的大量原始评测 JSON。
