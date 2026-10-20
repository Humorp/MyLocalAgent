# MyLocalAgent v1.7 — Persistent MCP Client Connections

## 本版目标

v1.6.2 已经能够从 `config/mcp_servers.json` 动态接入多个 MCP Server，但每次：

```text
tools/list
或
tools/call
```

都会重新创建 `Client`，stdio Server 也会重复启动和退出。

v1.7 改为：

```text
MyLocalAgent Host
      │
      ├─ MCP Client connection: demo       ─── demo_server.py
      │
      └─ MCP Client connection: filesystem ─── filesystem MCP Server
```

第一次 discovery 时建立连接，后续 Tool Call 复用同一个连接。

> MCP Python SDK v2 对 2026-07-28 协议已经不再使用旧式 protocol session 概念，因此本版更准确地叫 **Persistent Client Connections**，不是“持久 Session”。

---

## 需要替换的文件

把本包复制到：

```text
F:\AI\projects\MyLocalAgent
```

重点：

```text
backend\mcp_bridge.py       替换
frontend\app.py            替换
tests\mcp_smoke_test.py    替换
```

`backend/local_agent.py`、`config/mcp_servers.json` 等文件随包保留，和 v1.6.2 兼容。

---

## v1.7 新增的核心结构

```text
Streamlit / Agent Runtime（同步）
          │
          ▼
MCPConnectionManager
          │
          ├─ 后台 asyncio Event Loop Thread
          │
          ├─ demo Worker
          │     └─ 长期 Client connection
          │
          └─ filesystem Worker
                └─ 长期 Client connection
```

每个 Worker：

```text
启动 Client
  ↓
保持 async with Client(...) 打开
  ↓
通过 Queue 接收：
  tools/list
  tools/call
  ↓
程序需要重连/退出时再关闭 Client
```

---

## 为什么用了后台 Event Loop

现有 Streamlit 和 Agent Runtime 主要是同步代码；MCP Python SDK 的 Client 是 async API。

因此 v1.7 用：

```text
主线程
  ↓
run_coroutine_threadsafe(...)
  ↓
后台 asyncio Event Loop
  ↓
MCP Client
```

这样不用把整个 MyLocalAgent 一次性重写成 async 应用。

---

## 为什么每个 Server 使用长期 Worker Task

`async with Client(...)` 的进入和退出都由同一个长期 Task 管理。

这比在不同 Task 中手工调用 `__aenter__()` / `__aexit__()` 更稳，也更符合异步资源生命周期。

Worker 内部可以同时创建多个 Tool request Task，因此 v1.5 的并行 Tool Calls 仍然保留。

---

## 新增运行状态

Streamlit 左侧 `🔌 MCP 状态` 会显示：

```text
连接 ID
MCP Protocol Version
tools/list 次数
tools/call 次数
自动重连次数
```

例如：

```text
🟢 demo — 长连接在线 · 2 个 Tool
连接 ID：ab12cd34ef · 协议：2026-07-28 · tools/list：1 次 · tools/call：3 次
```

如果连续调用同一个 Server 的两个 Tool，`connection_id` 不变，就说明 Client connection 被复用。

---

## Smoke Test

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.mcp_smoke_test
```

测试会：

1. discovery `demo` + `filesystem`；
2. 连续调用两次 `mcp_demo__text_stats`；
3. 检查两次调用前后的 `connection_id` 是否一致；
4. 调用 Filesystem MCP；
5. 主动重建全部连接；
6. 检查重建后的 `connection_id` 是否变化；
7. 最后主动断开全部 MCP connection。

理想输出会包含：

```text
PASS: two tools/call requests reused one MCP Client connection
PASS: explicit rebuild created a new Client connection
```

---

## Streamlit 中的三个 MCP 控制按钮

### 重新读取配置并刷新 MCP 工具

```text
重新读取 mcp_servers.json
↓
关闭旧连接
↓
清空 Tool Cache
↓
按新配置重新 discovery
↓
建立新连接
```

### 仅重建 MCP 长连接

```text
配置不变
↓
断开全部 Client
↓
重新 discovery
↓
建立新 connection
```

适合 Server 卡住、Node 子进程异常时手动恢复。

### 断开全部 MCP 连接

只断开当前 connection；下一次 Agent 需要 MCP Tool 时会自动按需重新连接。

---

## 自动重连

如果某次 `tools/call` 抛出 transport / connection 异常，v1.7 会：

```text
第一次调用失败
↓
关闭该 Server 旧 Worker
↓
重新建立 Client connection
↓
同一个 Tool Call 自动重试一次
```

MCP Tool 自己返回 `is_error=true` 不属于连接异常，不会触发自动重连。

---

## 与 v1.6.2 最大区别

### v1.6.2

```text
调用 Tool A
→ 启动 Client / Server
→ tools/call
→ 关闭

调用 Tool B
→ 再启动 Client / Server
→ tools/call
→ 再关闭
```

### v1.7

```text
第一次 discovery
→ 启动 Client / Server
→ 保持连接

调用 Tool A
→ 复用

调用 Tool B
→ 复用

调用 Tool C
→ 复用

配置刷新 / 重连 / 程序退出
→ 才关闭
```

---

## 当前边界

本版重点仍是 stdio MCP。

`mcp_bridge.py` 对无认证的 Streamable HTTP URL 做了基础预留，但：

```text
OAuth
Bearer Token
自定义 Headers
远程 MCP 凭证管理
```

还没有正式做成产品级配置。

后续版本可以继续实现远程 MCP + Credentials，而不需要改 Agent Loop。
