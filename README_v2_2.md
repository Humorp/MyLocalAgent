# MyLocalAgent v2.2 — Web Search + Browser

这一版把学习主线从 llama.cpp / CUDA 拉回 Agent 上层。

默认 Chat Provider 继续使用 **Ollama**；Direct llama.cpp 保留为实验/对照后端，不再作为日常主线。

## 1. 新增能力

新增两个标准 Agent Tool：

- `web_search`：实时搜索公开互联网，返回标题、URL、摘要。
- `fetch_web_page`：访问公开 HTTP/HTTPS 页面并提取可读正文。

执行链：

```text
User
  ↓
Qwen / Agent Loop
  ↓
web_search
  ↓
搜索结果（title/url/snippet）
  ↓
fetch_web_page
  ↓
网页正文
  ↓
Qwen 综合回答
```

这里刻意没有直接把 DDGS 当成 MCP Server 接入，因为 v2.2 的学习目标是亲自理解一个 Web Tool 从 Tool Schema → Runtime Dispatch → 外部网络 → Tool Result 的完整过程。以后当然也可以把搜索能力换成 MCP、Brave Search API、Tavily 或其他 Provider。

## 2. 新增/修改文件

```text
backend/
├─ web_bridge.py          # 新增：Search/Browser 工具与安全边界
├─ local_agent.py         # 修改：把 Web Tool 加入 Tool Catalog / Dispatch
├─ runtime_config.py      # 修改：新增 web 配置
└─ health_check.py        # 修改：Web 依赖进入 Runtime Health

frontend/
└─ app.py                 # 修改：Web 状态 + Web Tool 轨迹显示

config/
└─ runtime.json           # 修改：版本 2.2 + web 配置

scripts/
└─ install_web_tools.ps1  # 新增：安装 ddgs / bs4 / requests

tests/
├─ web_tools_smoke_test.py
└─ web_tools_live_test.py
```

## 3. 安装依赖

在项目根目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File ".\scripts\install_web_tools.ps1"
```

脚本使用已有的：

```text
F:\AI\environments\streamlit\Scripts\python.exe
```

并通过 `uv pip install` 安装：

```text
ddgs
beautifulsoup4
requests
```

## 4. 先跑离线 Smoke Test

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.web_tools_smoke_test
```

理想结尾：

```text
=== PASS: v2.2 Web Search / Browser runtime is ready ===
```

它验证：

- 两个 Tool Schema 已注册；
- `file://`、localhost、私有地址被阻止；
- HTML 正文抽取正常；
- Web 依赖已安装。

## 5. 再跑联网测试

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.web_tools_live_test
```

理想结尾：

```text
=== PASS: v2.2 live Web Search + Browser is working ===
```

这一步会实际：

1. 搜索 `Model Context Protocol official documentation`；
2. 获取真实搜索结果；
3. 访问 `https://example.com`；
4. 提取网页正文。

## 6. 启动 UI

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

左侧会出现：

```text
🌐 Web Search / Browser
```

应看到：

```text
✅ DDGS Search 已安装
✅ Browser Fetch 依赖已安装
```

## 7. 第一组 Agent 测试

选择 **自研 Agent**，问：

```text
请搜索互联网，找出 Model Context Protocol 的相关资料。必须调用 web_search，并给出结果标题和 URL。
```

轨迹应包含：

```text
🌍 Web · 准备调用 web_search
Web工具 web_search 开始执行
Web工具 web_search 完成
```

## 8. 第二组 Agent 测试：Search → Browser

问：

```text
请先搜索 Model Context Protocol 的官方资料，再选择一个最相关网页调用 fetch_web_page 阅读正文，最后根据网页内容说明 MCP 是什么，并列出使用过的 URL。
```

理想流程：

```text
第1轮：web_search
  ↓
第2轮：fetch_web_page
  ↓
第3轮：最终回答
```

这正是 Hugging Face Agents Course 中 Browser/Web Agent 思路对应的实际练习。

## 9. 为什么 Browser Tool 要阻止内网地址

如果让 LLM 任意请求 URL，它可能访问：

```text
http://127.0.0.1
http://localhost
http://192.168.x.x
file://...
```

这会产生 SSRF / 本机服务探测风险。

因此 v2.2 的 `fetch_web_page` 会：

- 只允许 http / https；
- DNS 解析后拒绝 private / loopback / link-local / reserved 地址；
- 每次重定向重新做 URL 安全检查；
- 限制网页最大下载字节数；
- 限制返回模型的正文字符数。

这也是 Agent Tool 不应只考虑“能不能调用”，还要考虑“允许模型调用到什么范围”。

## 10. v2.2 暂时不做的事情

本版搜索到的网页只用于 **当前对话**，不会自动进入 RAG。

下一版 v2.3 再实现：

```text
Web Search
  ↓
Browser Fetch
  ↓
用户确认保存
  ↓
网页清洗
  ↓
Chunk
  ↓
Embedding
  ↓
RAG Knowledge Base
```

这样把“实时互联网知识”和“长期私有知识库”真正串起来。
