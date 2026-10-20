# MyLocalAgent v1.11 — Multi-Agent Orchestration

## 这一版解决什么问题

v1.10 已经实现显式 Workflow / State Machine；v1.11 在它之上加入真正的“角色化多 Agent 协作”。

当前仍然可以只使用同一个 `qwen38-agent:latest` 模型，但每个 Agent 拥有不同的角色 Prompt、输入上下文和职责，因此逻辑上是多个独立 Agent 实例，而不是一个 Agent 在一个上下文中随便换身份。

## 架构

```text
User
  ↓
Planner
  ↓  拆解任务
  ├─ Researcher ───→ RAG Retriever ─┐
  ├─ Data Analyst ─→ CSV Tool ──────┼→ Reviewer → Final Answer
  └─ Generalist ─────────────────────┘

互不依赖的 Worker 由 Orchestrator 并行调度。
```

角色：

- `Planner`：分析用户目标并生成 JSON 任务计划。
- `Researcher`：只能从本地 RAG 知识库取证，然后形成研究子结论。
- `Data Analyst`：调用 `analyze_csv` 获取真实统计，再解释数据。
- `Generalist`：处理不需要 RAG / CSV 的普通子任务。
- `Reviewer`：读取所有 Worker 输出，检查失败项并生成最终回答。

## 为什么这才叫 Multi-Agent

Multi-Agent 不要求必须是多个不同模型。关键是：

1. 不同 Agent 有独立角色与上下文；
2. Planner 明确分工；
3. Worker 之间不直接共享未审查的内部上下文；
4. Orchestrator 管理并发和消息流；
5. Reviewer 只根据 Worker 产物做最终整合。

以后 v2.x 做 Model Provider 抽象以后，也可以把不同角色换成不同模型。

## 新增文件

```text
backend/multi_agent_engine.py
    Planner / Worker Pool / Reviewer / Orchestrator

tests/multi_agent_smoke_test.py
    不调用模型的离线结构测试
```

## 修改文件

```text
frontend/app.py
    新增 Multi-Agent 模式、架构面板和执行轨迹

backend/rag_manager.py
    继续包含 v1.9.1 Windows SQLite close hotfix
```

## 先跑 Smoke Test

```powershell
cd "F:\AI\projects\MyLocalAgent"
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.multi_agent_smoke_test
```

理想结尾：

```text
=== PASS: v1.11 Multi-Agent orchestration is ready ===
```

这个 smoke test 不访问 Ollama，它只检查 Planner 后备逻辑、Plan 校验、CSV 选择和架构定义。

## UI 测试 1：单 Agent Worker

选择 `Multi-Agent 模式`：

```text
请解释 Agent、Workflow 和 Multi-Agent 的区别。
```

典型计划：

```text
Planner
→ Generalist
→ Reviewer
```

## UI 测试 2：RAG + CSV 两个 Worker

确保 RAG 已经有索引，并在当前对话上传 `experiment.csv`：

```text
请同时完成两个互不依赖的任务：
1. 根据我的 RAG 知识库解释 DBSCAN；
2. 分析 experiment.csv 的行数、列数、缺失值和数值字段统计。
最后把两部分结果整合成一个回答。
```

理想轨迹：

```text
Planner
↓
Researcher ───────┐
                  ├─ parallel workers
Data Analyst ─────┘
↓
Reviewer
↓
Final Answer
```

工具卡片仍然会显示 `search_knowledge_base` 和 `analyze_csv`，同时标注它属于哪个 Worker Agent。

## 关于“并行”的一个重要现实

Python Orchestrator 会并行调度 Worker；但当前所有角色最终都调用同一个本地 Qwen 27B / Ollama / RTX 4090，因此模型推理层可能排队或争抢 GPU，不保证总耗时按 Agent 数量线性下降。

这版的重点是理解 **Multi-Agent orchestration**，不是追求多模型并发性能。
