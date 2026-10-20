# MyLocalAgent v2.3 — Web → RAG Knowledge Ingestion

## 这一版解决什么问题

v2.2 已经能：

```text
Web Search → 找 URL → Browser Fetch → Qwen 回答
```

但网页只在**本轮任务**里使用，下一次对话并不会自动成为你的长期知识。

v2.3 增加：

```text
Web Search
   ↓
Browser Fetch
   ↓
用户明确确认“保存”
   ↓
重新安全抓取完整正文
   ↓
Markdown 标准化
   ↓
Chunk
   ↓
Embedding
   ↓
SQLite RAG Vector Store
   ↓
以后可以 search_knowledge_base 再次检索
```

这形成了第一条完整的：

> 获取知识 → 使用知识 → 用户确认 → 沉淀知识 → 再次使用知识

闭环。

---

## 为什么不让 Agent 自动把搜索结果全塞进 RAG？

因为搜索结果可能包含重复网页、广告、低质量博客、错误内容和临时信息。

因此 v2.3 的策略是：

```text
读取 RAG：低风险，可由 Agent 自动进行
写入 RAG：会改变长期知识库，必须用户明确确认
```

Agent 可以建议“这篇网页值得保存”，但不能自己静默写入。

---

## 新增/修改文件

```text
backend/
├─ knowledge_ingestion.py   # 新增：Web → RAG 写入层
├─ rag_manager.py           # 增加 source_kind / URL / title 元数据与 SQLite 迁移
├─ web_bridge.py            # 增加适合知识沉淀的 fetch_web_document()
└─ local_agent.py           # 明确网页不会自动写 RAG

frontend/
└─ app.py                   # Tool 卡片“保存此网页到 RAG” + 手动 URL 入库

config/
└─ runtime.json             # v2.3 + knowledge_ingestion 配置

tests/
├─ web_to_rag_smoke_test.py
└─ web_to_rag_live_test.py
```

没有新增 Python 依赖。继续使用 v2.2 已安装的 `requests`、`beautifulsoup4` 和 DDGS。

---

## 第一步：覆盖升级包

把本升级包中的目录合并覆盖到：

```text
F:\AI\projects\MyLocalAgent
```

不要删除原项目，升级包只包含 v2.3 需要修改/新增的文件。

---

## 第二步：离线 Smoke Test

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.web_to_rag_smoke_test
```

正常最后应看到：

```text
=== PASS: v2.3 Web -> RAG knowledge loop is ready ===
```

这个测试使用临时 SQLite 和模拟 Embedding，不污染正式 RAG，也不需要联网。

---

## 第三步：可选联网测试

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.web_to_rag_live_test
```

它会安全抓取 `https://example.com`，但仍写入临时知识库，不污染正式数据。

---

## 第四步：启动 Streamlit

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

标题应显示 v2.3。

---

## 验收方法 A：Agent 搜索网页后保存

选择 **自研 Agent**，例如问：

> 请搜索 Model Context Protocol 的官方资料，再读取最相关的一个网页并告诉我主要内容。

当 `fetch_web_page` Tool 卡片出现后，展开它，会看到：

```text
📥 保存此网页到 RAG 知识库
```

点击以后系统才会：

```text
重新抓取 → Chunk → Embedding → 写入 RAG
```

随后在左侧 `📚 RAG 知识库` 中会看到带 `🌐` 的网页来源以及原始 URL。

之后可以关闭联网需求，再问：

> 必须只根据我的 RAG 知识库回答：刚才保存的 MCP 网页讲了什么？

此时应调用 `search_knowledge_base`，并在检索结果里保留网页标题和 URL。

---

## 验收方法 B：直接把一个 URL 存入知识库

左侧：

```text
🌐 Web Search / Browser
  ↓
🧠 Web → RAG 知识沉淀
```

填入公开网页 URL，然后点击：

```text
📥 抓取并保存到 RAG
```

这条路径不需要先让 Agent 搜索，适合你已经知道 URL 的情况。

---

## 数据库升级说明

你的旧 `knowledge_base.db` 不需要删除。

v2.3 启动时会自动给 `rag_sources` 增加：

```text
source_kind     file / web
source_url      网页原始 URL
source_title    网页标题
metadata_json   扩展元数据
```

旧文件自动视为：

```text
source_kind = file
```

因此原来的 RAG 文档可以继续使用。

---

## 这一版需要理解的三个概念

### Retrieval 和 Ingestion 不是一回事

```text
Retrieval：从知识库查资料
search_knowledge_base

Ingestion：向知识库写新资料
Web → RAG Save
```

### 临时上下文和长期知识不是一回事

Browser Fetch 得到的正文默认只参与当前 Agent 任务。

只有显式保存后，它才进入长期 RAG。

### 写知识库属于有副作用的动作

搜索和读取基本是 read-only；写入 RAG 会改变未来检索结果，所以需要人为确认。

这和前面学习的 Tool Permission / Side Effect 是同一类工程思想。

---

## 下一阶段

v2.4 建议进入 **Agent Evaluation / Benchmark**，而不是继续无止境堆功能：

```text
测试集
↓
Agent 执行
↓
Tool 选择是否正确
↓
任务是否完成
↓
轮数 / 延迟 / Tool 错误
↓
LLM-as-a-Judge / 规则评分
```

之后再用 smolagents / LlamaIndex / LangGraph 对照复现我们已经亲手实现过的能力。
