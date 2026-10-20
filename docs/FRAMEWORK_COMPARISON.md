# Framework Comparison

## 1. smolagents vs MyLocalAgent

MyLocalAgent 手写了 message loop、tool schema、tool execution、observation 回填与多轮停止条件。`ToolCallingAgent` 把这些封装在 `MultiStepAgent` 中。对照时重点观察：我们原来需要维护的 while loop、memory steps、tool-call parsing，在框架里变成了 Agent 类的职责。

## 2. LlamaIndex vs MyLocalAgent RAG

MyLocalAgent 手写：文本读取 → Chunk → Ollama Embedding → SQLite vector → cosine similarity → Top-K。LlamaIndex 使用 `Document`、`VectorStoreIndex`、`QueryEngine` 把数据加载、Node/chunk、Embedding、检索和回答组合起来。

## 3. LangGraph vs MyLocalAgent Workflow

MyLocalAgent v1.10 自己定义 State、Node、Edge、Conditional Routing；LangGraph 的 `StateGraph`、`add_node`、`add_edge`、`add_conditional_edges` 正好对应这些概念。

## 结论

框架不是“比自研 Agent 更神秘”的东西。它们主要提供标准化抽象、状态管理、持久化、重试、可观测性和生态集成。先手写一遍再学习框架，最大的收益是能判断什么时候需要框架、什么时候几百行普通 Python 已经足够。
