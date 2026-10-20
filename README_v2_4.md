# MyLocalAgent v2.4 — Agent Evaluation / Benchmark

v2.4 不再继续堆新的 Tool，而是开始回答一个更重要的问题：**Agent 到底做得好不好？**

## 1. 新增能力

本版新增：

- `backend/evaluation_engine.py`：评测运行时
- `config/eval_cases.json`：测试题库 / Benchmark 定义
- `tests/evaluation_smoke_test.py`：纯离线评分逻辑测试
- `tests/evaluation_live_test.py`：真实 Agent Benchmark
- `scripts/run_evaluation.ps1`：一键运行 core benchmark
- Streamlit 侧栏 `📊 Agent Evaluation / Benchmark`

评测报告保存在：

```text
data/evaluations/
```

每次运行都会生成独立 JSON 报告，方便以后比较不同版本。

---

## 2. 为什么现在需要 Evaluation

前面的版本已经实现：

```text
Tool Calling
Memory
Files
MCP
RAG
Workflow
Multi-Agent
Web Search
Browser
Web → RAG
```

如果继续只加功能，会越来越难判断某次代码修改到底是升级还是退化。

v2.4 开始建立固定测试题：

```text
固定 Prompt
   ↓
真实 Agent Loop
   ↓
记录 Tool Call / 参数 / Tool Result / 轮数 / 耗时 / 最终回答
   ↓
规则评分
   ↓
可选 LLM-as-a-Judge
   ↓
JSON Benchmark Report
```

---

## 3. 当前 core 套件

`config/eval_cases.json` 默认有 3 个无需 Web/RAG/MCP 的稳定回归 Case：

1. **calculator_exact**
   - 必须调用 `calculator`
   - 必须得到 `335143299`
   - 不应调用 Web/RAG

2. **parallel_calculators**
   - 同一轮请求两个 `calculator`
   - 验证 Parallel Tool Calling
   - 结果必须包含 `83810205` 与 `55555`

3. **no_tool_control**
   - 明确要求不要调用任何 Tool
   - 验证 Agent 是否会“乱用工具”

另有 `web` 套件，需要联网，验证 `web_search + fetch_web_page`。

---

## 4. 评分组成

默认 deterministic score：

```text
10%  Agent 是否成功完成
40%  Tool Selection
35%  最终回答规则
15%  Efficiency
```

Tool Selection 会检查：

- 应该调用什么 Tool
- 调用了几次
- 是否调用了禁止 Tool
- 是否真的并行调用

Answer Rule 会检查：

- 必须包含的内容
- Regex
- Exact Answer

Efficiency 会检查：

- 最大轮数
- 最大 Tool Call 次数
- 可选最大耗时

默认 `80` 分为通过线，可在 `runtime.json` 修改。

---

## 5. LLM-as-a-Judge

UI 中可以开启：

```text
启用 LLM-as-a-Judge
```

开启后，每个 Case 会额外调用一次当前 Chat Provider，让模型只做评审：

```json
{
  "score": 0-100,
  "reason": "..."
}
```

最终分数：

```text
70% deterministic rules
+
30% LLM Judge
```

默认关闭，因为：

- 更慢
- Judge 本身也可能有偏差
- 固定回归测试优先使用可重复的规则评分

---

## 6. 升级步骤

把升级包内容合并覆盖到：

```text
F:\AI\projects\MyLocalAgent
```

本版没有新的 Python 依赖。

### 先跑离线测试

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.evaluation_smoke_test
```

最后应看到：

```text
=== PASS: v2.4 Agent Evaluation runtime is ready ===
```

### 再跑真实 core benchmark

确保 Ollama 和 `qwen38-agent:latest` 正常：

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.evaluation_live_test --suite core
```

或者：

```powershell
powershell -ExecutionPolicy Bypass -File ".\scripts\run_evaluation.ps1"
```

### 带 LLM Judge

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.evaluation_live_test --suite core --judge
```

---

## 7. UI 使用

重启 Streamlit：

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

侧栏展开：

```text
📊 Agent Evaluation / Benchmark
```

可以：

- 选择 `core` / `web` 套件
- 开关 LLM-as-a-Judge
- 一键跑完整套件
- 查看通过率 / 平均分 / Tool 成功率 / 平均轮数
- 展开单个 Case 看 Tool 和评分细节
- 导出 JSON
- 查看最近评测历史

---

## 8. 以后怎么用它比较版本

以后每加一个功能或改一版 Prompt，都先跑：

```text
v2.4 core benchmark
```

例如：

```text
版本 A：
通过率 100%
平均分 97
平均轮数 1.67

版本 B：
通过率 66.7%
平均分 81
平均轮数 2.67
```

这样就能知道：

> 某次“优化”到底真的优化了，还是把 Tool Calling 稳定性改坏了。

这就是 Evaluation 与普通“自己随便问几个问题试试”的区别。

---

## 9. 下一阶段

v2.5 建议不再从零写新底层，而开始做**成熟 Agent Framework 对照实践**：

```text
MyLocalAgent 自研 Runtime
        ↕
smolagents
LlamaIndex
LangGraph
```

选择几个我们已经自己实现过的任务重新用框架完成，观察框架替我们封装掉了什么。这会比继续无止境增加自研基础设施更有学习价值。
