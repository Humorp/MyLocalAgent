# MyLocalAgent v1.8 — Remote MCP + Credentials

## 1. 本版目标

v1.7 已经实现：Host 长期维护多个 MCP Client connection。

v1.8 增加两件事：

1. `stdio` 之外，正式支持 **Streamable HTTP MCP Server**；
2. 远程 MCP 的 Bearer Token 不写入 `mcp_servers.json`，只从环境变量读取。

整体结构：

```text
MyLocalAgent Host
      │
      ├─ stdio Client ────── demo / filesystem MCP Server
      │
      └─ HTTP Client ─────── Remote MCP Server
             │
             └─ Authorization: Bearer <secret from env>
```

## 2. 主要文件变化

### `backend/mcp_bridge.py`

新增：

- `streamable-http` transport；
- `httpx2.AsyncClient`；
- Bearer Token 环境变量读取；
- 远程 HTTP Client 与 MCP Client 的统一生命周期；
- UI 状态中显示 `auth_type / credential_env / credential_available`，但绝不显示 Secret。

### `config/mcp_servers.json`

新增 `remote_demo`：

```json
{
  "remote_demo": {
    "enabled": false,
    "transport": "streamable-http",
    "url": "http://127.0.0.1:8765/mcp",
    "auth": {
      "type": "bearer",
      "token_env": "MYLOCALAGENT_REMOTE_MCP_TOKEN"
    }
  }
}
```

注意：JSON 中只有 **环境变量名称**，没有 Token 值。

### `mcp_servers/remote_demo_server.py`

教学用远程 HTTP MCP Server，提供：

- `remote_echo`
- `whoami`
- `server_time`

Server 使用 Bearer Token 保护 `/mcp`。

### `tests/remote_mcp_smoke_test.py`

自动完成：

1. 启动远程 HTTP MCP Server；
2. 用正确 Bearer Token discovery；
3. 调用 Tool；
4. 检查 persistent connection ID；
5. 故意改成错误 Token，验证认证失败；
6. 恢复 Token 并重新连接。

---

## 3. 安装依赖

如果 v1.7 已经安装 `mcp>=2,<3`，通常只需确认 uvicorn：

```powershell
uv pip install --python "F:\AI\environments\streamlit\Scripts\python.exe" "mcp>=2,<3" "uvicorn>=0.30"
```

---

## 4. 推荐：先运行自动 Smoke Test

```powershell
cd "F:\AI\projects\MyLocalAgent"

& "F:\AI\environments\streamlit\Scripts\python.exe" -m tests.remote_mcp_smoke_test
```

测试脚本自己启动并关闭 Remote MCP Demo，不需要手工改 JSON。

理想结果包括：

```text
PASS: server is listening ...
PASS: remote tools/call reused one persistent MCP Client connection
PASS: remote MCP rejected the wrong Bearer Token
PASS: correct credential restored the remote MCP connection
```

---

## 5. 在 Streamlit 中手工体验 Remote MCP

### PowerShell A：启动 Remote MCP Server

先给当前 PowerShell 设置一个临时 Secret：

```powershell
$env:MYLOCALAGENT_REMOTE_MCP_TOKEN="replace-with-a-long-random-dev-token"
```

然后：

```powershell
cd "F:\AI\projects\MyLocalAgent"

powershell -ExecutionPolicy Bypass -File ".\scripts\start_remote_mcp_demo.ps1"
```

保持这个窗口打开。

### PowerShell B：启动 MyLocalAgent

这个 PowerShell **也必须有同一个环境变量**：

```powershell
$env:MYLOCALAGENT_REMOTE_MCP_TOKEN="replace-with-a-long-random-dev-token"
```

然后启动 Streamlit：

```powershell
& "F:\AI\environments\streamlit\Scripts\python.exe" -m streamlit run "F:\AI\projects\MyLocalAgent\frontend\app.py"
```

### 开启 `remote_demo`

打开：

```text
config/mcp_servers.json
```

把：

```json
"enabled": false
```

改成：

```json
"enabled": true
```

仅修改 `remote_demo` 这一项。

然后在 Streamlit 左侧点：

```text
🔄 重新读取配置并刷新 MCP 工具
```

应该看到：

```text
remote_demo — 长连接在线 · 3 个 Tool
传输：streamable-http
Endpoint：http://127.0.0.1:8765/mcp
鉴权：bearer
Secret：MYLOCALAGENT_REMOTE_MCP_TOKEN
✅ 已从环境变量加载
```

不会显示 Token 的实际值。

---

## 6. Agent 测试问题

选择 **自研 Agent**，测试：

```text
必须调用 remote_demo MCP 的 remote_echo 工具，把 “Hello Remote MCP” 发给远程服务，并告诉我返回了什么。
```

再测试：

```text
必须调用 remote_demo MCP 的 whoami 工具，告诉我远程 MCP Server 识别出的 subject、client_id 和 scopes。
```

---

## 7. 接真正的远程 MCP Server

如果第三方给你的信息是：

```text
MCP Endpoint: https://example.com/mcp
Bearer Token: 由你的账户生成
```

不要把 Token 写进 JSON。

例如先在 Windows 环境中准备：

```powershell
$env:EXAMPLE_MCP_TOKEN="your-secret"
```

然后在 `mcp_servers.json` 中增加：

```json
"example": {
  "enabled": true,
  "transport": "streamable-http",
  "url": "https://example.com/mcp",
  "allowed": true,
  "timeout": 30,
  "auth": {
    "type": "bearer",
    "token_env": "EXAMPLE_MCP_TOKEN"
  }
}
```

MyLocalAgent 会：

```text
读取 JSON
  ↓
发现 transport=streamable-http
  ↓
从 EXAMPLE_MCP_TOKEN 读取 Secret
  ↓
创建 HTTP Client
  ↓
Authorization: Bearer ...
  ↓
连接远程 MCP Server
  ↓
tools/list
  ↓
把 Tool Schema 加入 Qwen
  ↓
Qwen 产生 Tool Call
  ↓
tools/call
```

Agent Loop 本身不需要针对这个 Server 重写。

---

## 8. 安全边界

v1.8 做到：

- Token 不进入 Git 仓库配置；
- UI 不显示 Token；
- Server 仍可用 `tool_allowlist` 限制模型可见工具；
- `allowed=false` 仍可整体禁止某 Server；
- HTTPS 远程地址可以直接使用。

教学 `remote_demo_server.py` 使用的是**静态 Bearer Token**。
生产级远程 MCP 通常应使用 OAuth 2.1 / JWT / token introspection，而不是共享固定 Token。

---

## 9. v1.8 与 v1.7 的本质区别

v1.7：

```text
Host
  ↓
Client
  ↓ stdio
本机 MCP Server
```

v1.8：

```text
Host
  ↓
Persistent MCP Client
  ├─ stdio ────────────── 本地 Server
  └─ Streamable HTTP ──── 远程 Server
                              ↑
                         Bearer Credential
```

这意味着你的 MCP Host 已经不再局限于“在本机启动插件”，而可以真正连接网络上的 MCP 服务。
