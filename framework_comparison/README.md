# Framework Comparison Lab

这个目录不是用来替换 MyLocalAgent，而是完成项目毕业前的“框架对照实验”。同一个概念分别用成熟框架再实现一次：

- `smolagents_tool_agent.py`：对应我们手写的 Agent Loop + Tool Calling。
- `llamaindex_rag.py`：对应我们手写的 Chunk + Embedding + Vector Retrieval + RAG。
- `langgraph_workflow.py`：对应我们手写的 State + Node + Edge + Conditional Routing。

推荐顺序：先读代码，再运行，然后把每个框架的 20~50 行核心代码与 MyLocalAgent 自研模块对照。目标不是重新学习所有框架 API，而是确认你已经知道“框架替你省掉了什么”。
