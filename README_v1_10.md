# MyLocalAgent v1.10 — Workflow / State Machine

## 这一版解决什么问题

v1.9 的自研 Agent 是“模型驱动”的：模型每轮决定调用哪个 Tool、是否继续、下一步做什么。

v1.10 新增“Workflow 模式”，用代码显式规定：

- Node：每一步具体做什么
- Edge：节点之间如何连接
- State：整个流程共享的数据
- Conditional Routing：满足什么条件走哪条分支

## 当前 Workflow 图

```text
START
  ↓
route_task
  ├─ RAG → rag_retrieve ─┐
  ├─ CSV → csv_analyze ──┼→ compose_answer → validate_output → END
  └─ General → general_answer ───────────────→ validate_output → END

任意关键节点失败 → error_answer → END
```

## Agent 与 Workflow 的区别

Agent：

```text
User → LLM → Tool? → LLM → Tool? → ... → Answer
```

下一步主要由 LLM 决定。

Workflow：

```text
START → Node → Conditional Edge → Node → Validation → END
```

下一步由程序预先定义的图控制；模型只在需要语言生成的节点中工作。

## 新增文件

```text
backend/workflow_engine.py
    Workflow State / Node / Edge / Router / Runner

tests/workflow_smoke_test.py
    不调用模型的快速状态机测试
```

## 修改文件

```text
frontend/app.py
    新增 Workflow 模式和可视化 Workflow Trace

backend/rag_manager.py
    已包含 v1.9.1 Windows SQLite connection close hotfix
```

## 先跑 Smoke Test

```powershell
cd "F:\AI\projects\MyLocalAgent"
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.workflow_smoke_test
```

理想结尾：

```text
=== PASS: v1.10 Workflow / State Machine is ready ===
```

## UI 测试 1：RAG 分支

先确保 RAG 已经有索引，然后选择 `Workflow 模式`：

```text
请根据我的 RAG 知识库回答：DBSCAN 是什么？
```

应该看到：

```text
START
→ route_task
→ route = rag
→ rag_retrieve
→ compose_answer
→ validate_output
→ END
```

## UI 测试 2：CSV 分支

在当前对话上传 `experiment.csv`：

```text
请分析 experiment.csv 的行数、列数、缺失值和数值字段统计。
```

应该看到：

```text
START
→ route_task
→ route = csv
→ csv_analyze
→ compose_answer
→ validate_output
→ END
```

## UI 测试 3：General 分支

```text
请解释 Agent 和 Workflow 的区别。
```

应该看到：

```text
START
→ route_task
→ route = general
→ general_answer
→ validate_output
→ END
```

## 这一版最应该理解的 Python / Agent 概念

### State

一个 Python `dict` 在节点之间传递：

```python
state = {
    "user_message": "...",
    "route": "rag",
    "evidence": {...},
    "final_answer": "...",
}
```

### Node

普通 Python 函数，读取和修改 State：

```python
def route_task_node(state):
    ...
```

### Edge

决定当前 Node 完成后跳到哪里：

```python
resolve_next_node(current_node, state)
```

### Conditional Edge

同一个节点完成后，根据 State 走不同方向：

```text
route_task
├─ rag
├─ csv
└─ general
```

这就是 LangGraph 等图式 Agent Framework 最基础的思想。
