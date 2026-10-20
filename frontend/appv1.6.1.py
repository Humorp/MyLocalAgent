import json

import requests

import streamlit as st

import sys

from pathlib import Path



PROJECT_ROOT = Path(__file__).resolve().parent.parent



if str(PROJECT_ROOT) not in sys.path:

    sys.path.insert(0, str(PROJECT_ROOT))



from backend.agent_client import ask_agent_with_trace

# from backend.local_agent import run_local_agent



from backend.local_agent import (

    run_local_agent_stream,

)



from backend.database import (

    init_db,

    create_conversation,

    get_conversations,

    get_messages,

    add_message,

    rename_conversation,

    delete_conversation,

    add_agent_protocol_messages,

    get_agent_protocol_messages,

)



from backend.file_manager import (

    save_uploaded_file,

    list_uploaded_files,

)

from backend.mcp_bridge import (
    get_mcp_status,
    refresh_mcp_tools,
)





OLLAMA_URL = "http://127.0.0.1:11434/api/chat"

MODEL_NAME = "qwen38-agent:latest"

# 页面配置

st.set_page_config(page_title="MyLocalAgent", page_icon="🤖", layout="centered")

init_db()

st.title("🤖 MyLocalAgent")

st.caption("Qwen3.8-27B | RTX 4090 | Local AI")



# 初始化聊天历史





if "conversation_id" not in st.session_state:

    conversations = get_conversations()



    if conversations:

        st.session_state.conversation_id = conversations[0]["id"]



    else:

        st.session_state.conversation_id = create_conversation()





if "messages" not in st.session_state:

    st.session_state.messages = get_messages(st.session_state.conversation_id)



# 4. 左侧设置面板

with st.sidebar:

    if st.button(

        "➕ 新对话",

        use_container_width=True,

    ):

        new_id = create_conversation()



        st.session_state.conversation_id = new_id



        st.session_state.messages = []



        st.rerun()



    st.subheader("最近对话")



    conversations = get_conversations()



    for conversation in conversations:

        conversation_id = conversation["id"]



        title = conversation["title"]



        if st.button(

            title,

            key=f"conversation_{conversation_id}",

            use_container_width=True,

        ):

            st.session_state.conversation_id = conversation_id



            st.session_state.messages = get_messages(conversation_id)



            st.rerun()

    st.divider()



    # ==============================

    # 重命名当前对话

    # ==============================



    current_id = st.session_state.conversation_id



    # 找到当前对话原来的标题

    current_title = next(

        (

            conversation["title"]

            for conversation in conversations

            if conversation["id"] == current_id

        ),

        "新对话",

    )



    new_title = st.text_input(

        "重命名当前对话",

        value=current_title,

        key=f"rename_{current_id}",

    )



    if st.button(

        "保存名称",

        use_container_width=True,

    ):

        new_title = new_title.strip()



        if new_title:

            rename_conversation(

                current_id,

                new_title,

            )



            st.rerun()

    st.divider()



    # ========================================

    # 当前对话文件

    # ========================================



    st.subheader("当前对话文件")



    uploaded_file = st.file_uploader(

        "上传 TXT / MD / CSV",

        type=[

            "txt",

            "md",

            "csv",

        ],

        key=(f"upload_{st.session_state.conversation_id}"),

    )



    if uploaded_file is not None:

        try:

            file_info = save_uploaded_file(

                uploaded_file,

                st.session_state.conversation_id,

            )



            st.success(f"已上传：{file_info['name']}")



        except ValueError as e:

            st.error(str(e))



    # 获取当前对话的全部文件

    uploaded_files = list_uploaded_files(st.session_state.conversation_id)



    if uploaded_files:

        st.caption("已上传文件")



        for file_info in uploaded_files:

            file_size_kb = file_info["size"] / 1024



            st.write(f"📎 {file_info['name']} ({file_size_kb:.1f} KB)")

    st.divider()



    st.header("模型设置")



    mode = st.radio(

        "运行模式",

        [

            "普通聊天",

            "Langflow Agent",

            "自研 Agent",

        ],

    )



    st.write("当前模型：")

    st.code(MODEL_NAME)



    thinking_enabled = st.toggle(

        "启用思考模式",

        value=False,

        help="目前控制普通聊天和自研 Agent；Langflow Agent 的思考设置由 Langflow 内部模型配置决定。",

    )



    # ========================================
    # MCP 状态
    # ========================================

    with st.expander("🔌 MCP 状态"):

        mcp_status = get_mcp_status()

        if mcp_status["sdk_installed"]:

            st.success("MCP Python SDK 已安装")

            servers = mcp_status[
                "enabled_servers"
            ]

            st.caption(
                "已启用 Server："
                + (
                    ", ".join(servers)
                    if servers
                    else "无"
                )
            )

            cached_tools = mcp_status[
                "cached_tools"
            ]

            if cached_tools:
                st.caption(
                    "已发现 MCP Tools"
                )
                st.code(
                    "\n".join(cached_tools)
                )

            if mcp_status[
                "last_discovery_error"
            ]:
                st.warning(
                    "最近一次 MCP Discovery 失败："
                    + mcp_status[
                        "last_discovery_error"
                    ]
                )

            if st.button(
                "🔄 刷新 MCP 工具",
                use_container_width=True,
            ):

                schemas = refresh_mcp_tools()

                if schemas:
                    st.success(
                        f"发现 {len(schemas)} 个 MCP Tool"
                    )
                else:
                    status_after = get_mcp_status()
                    st.error(
                        status_after.get(
                            "last_discovery_error"
                        )
                        or "没有发现 MCP Tool"
                    )

        else:

            st.warning(
                "尚未安装 MCP Python SDK"
            )

            st.code(
                'uv pip install --python "F:\\AI\\environments\\streamlit\\Scripts\\python.exe" "mcp>=2,<3"'
            )



    st.divider()



    if st.button("🗑 删除当前对话"):

        delete_conversation(st.session_state.conversation_id)



        conversations = get_conversations()



        if conversations:

            new_id = conversations[0]["id"]



        else:

            new_id = create_conversation()



        st.session_state.conversation_id = new_id



        st.session_state.messages = get_messages(new_id)



        st.rerun()





def render_tool_events(tool_events):



    for tool in tool_events:

        # ------------------------------

        # 工具名称

        # ------------------------------



        name = tool.get(

            "name",

            "Tool",

        )



        # ------------------------------

        # 工具耗时

        # ------------------------------



        latency_ms = tool.get(

            "latency_ms",

            0,

        )



        # ------------------------------

        # 输入参数

        #

        # Langflow 使用 inputs

        # 自研 Agent 使用 arguments

        # ------------------------------



        inputs = tool.get(

            "inputs",

            tool.get(

                "arguments",

                {},

            ),

        )



        # ------------------------------

        # 工具输出

        #

        # Langflow 使用 outputs

        # 自研 Agent 使用 result

        # ------------------------------



        outputs = tool.get(

            "outputs",

            tool.get(

                "result",

                {},

            ),

        )



        # ------------------------------

        # 状态

        # ------------------------------



        status = tool.get("status")



        # 自研 Agent 默认没有 status，

        # 根据 result.success 自动判断。

        if status is None:

            if isinstance(outputs, dict) and outputs.get(

                "success",

                True,

            ):

                status = "ok"



            else:

                status = "error"



        # ------------------------------

        # Agent Loop 轮次

        # ------------------------------



        iteration = tool.get("iteration")
        source = tool.get(
            "source",
            "native",
        )



        title = f"🔧 {name} · {latency_ms} ms"



        if iteration:

            title += f" · 第 {iteration} 轮"

        if tool.get("parallel"):

            title += " · ⚡并行"

        if source == "mcp":

            title += " · 🌐MCP"



        # ------------------------------

        # 显示 Tool Call

        # ------------------------------



        with st.expander(title):

            source_label = (
                "MCP Server"
                if source == "mcp"
                else "Native Tool"
            )

            st.caption(
                f"状态：{status} · 来源：{source_label}"
            )



            st.markdown("**输入参数**")



            st.json(inputs)



            st.markdown("**工具输出**")



            st.json(outputs)

    # 5. 显示已有聊天记录




# ========================================
# Agent Trace UI
# ========================================

def render_agent_trace(
    container,
    trace_lines,
):

    if not trace_lines:
        return


    trace_text = "\n\n".join(
        trace_lines
    )


    container.markdown(
        "### 🧭 Agent 执行轨迹\n\n"
        + trace_text
    )



for message in st.session_state.messages:

    with st.chat_message(message["role"]):

        tools = message.get("tools", [])



        if tools:

            render_tool_events(tools)



        st.markdown(message["content"])





# 6. 定义 Ollama API 调用函数

def ask_ollama(messages, thinking):



    # 构造发送给 Ollama 的请求数据

    payload = {

        "model": MODEL_NAME,

        "messages": messages,

        "stream": True,

        "think": thinking,

    }

    # 向 Ollama 发送 POST 请求

    with requests.post(

        OLLAMA_URL, json=payload, stream=True, timeout=(10, 600)

    ) as response:

        # 检查 HTTP 请求是否成功

        response.raise_for_status()



        # 持续接收模型返回的数据

        for line in response.iter_lines():

            # 跳过空行

            if not line:

                continue



            # 把 JSON 数据转换成 Python 字典

            data = json.loads(line)



            # 检查 Ollama 是否返回错误

            if "error" in data:

                raise RuntimeError(data["error"])



            # 获取模型新生成的正文片段

            content = data.get("message", {}).get("content", "")



            # 有新内容时，把它交给 UI

            if content:

                yield content





# 7. 接收用户输入

# ========================================





prompt = st.chat_input("请输入你的问题...")





# ========================================

# 只有真正提交新消息时，

# 才执行下面所有代码

# ========================================



if prompt:

    # 默认本轮没有调用工具

    tool_events = []



    reply = ""



    # ====================================

    # 1. 保存用户消息到当前页面状态

    # ====================================



    st.session_state.messages.append(

        {

            "role": "user",

            "content": prompt,

        }

    )



    # ====================================

    # 2. 永久保存用户消息到 SQLite

    # ====================================



    add_message(

        st.session_state.conversation_id,

        "user",

        prompt,

        [],

    )



    # ====================================

    # 3. 第一条消息自动作为标题

    # ====================================



    if len(st.session_state.messages) == 1:

        title = prompt[:20]



        if len(prompt) > 20:

            title += "..."



        rename_conversation(

            st.session_state.conversation_id,

            title,

        )



    # ====================================

    # 4. 给两个 Agent 准备文件上下文

    # ====================================



    # 没有上传文件时，

    # agent_prompt 就等于原始问题

    agent_prompt = prompt



    uploaded_files = list_uploaded_files(st.session_state.conversation_id)



    if uploaded_files:

        file_lines = []



        for file_info in uploaded_files:

            file_lines.append(f"- {file_info['relative_path']}")



        file_context = "\n".join(file_lines)



        agent_prompt = (

            f"{prompt}\n\n"

            "[系统提供的当前对话文件]\n"

            f"{file_context}\n\n"

            "如果用户的问题涉及这些文件，"

            "请调用合适的文件工具读取或分析，"

            "不要凭空猜测文件内容。"

        )



    # ====================================

    # 5. 立即显示用户刚刚发送的消息

    # ====================================



    with st.chat_message("user"):

        st.markdown(prompt)



    # ====================================

    # 6. AI 开始回答

    # ====================================



    with st.chat_message("assistant"):

        try:

            # 普通 Chat 使用最近 12 条消息

            recent_messages = st.session_state.messages[-12:]



            # =================================

            # 模式一：普通聊天

            # =================================



            if mode == "普通聊天":

                reply = st.write_stream(

                    ask_ollama(

                        recent_messages,

                        thinking_enabled,

                    )

                )



            # =================================

            # 模式二：Langflow Agent

            # =================================



            elif mode == "Langflow Agent":

                with st.spinner("Langflow Agent 正在处理任务..."):

                    result = ask_agent_with_trace(

                        agent_prompt,

                        st.session_state.conversation_id,

                    )



                reply = result["reply"]



                tool_events = result["tools"]



                render_tool_events(tool_events)



                st.markdown(reply)



            # =================================

            # 模式三：自研 Agent

            # =================================



            elif mode == "自研 Agent":
                # ====================================
                # 1. 恢复完整 Agent Protocol
                # ====================================

                protocol_history = get_agent_protocol_messages(
                    st.session_state.conversation_id
                )

                # ====================================
                # 2. 第一次使用自研 Agent 时，
                #    用普通聊天历史初始化上下文
                # ====================================

                if not protocol_history:
                    # 当前用户消息已经在前面 append，
                    # 所以排除最后一条。
                    local_history = st.session_state.messages[:-1]
                    local_history = local_history[-12:]

                    protocol_history = []

                    for message in local_history:
                        if message["role"] in ("user", "assistant"):
                            protocol_history.append(
                                {
                                    "role": message["role"],
                                    "content": message["content"],
                                }
                            )

                    if protocol_history:
                        add_agent_protocol_messages(
                            st.session_state.conversation_id,
                            protocol_history,
                        )


                # ====================================
                # 3. 初始化本轮 UI 状态
                # ====================================

                thinking_text = ""
                reply_text = ""
                tool_events = []
                trace_lines = []

                generation_trace_added = False


                # 这些容器的创建顺序就是页面最终显示顺序：
                # 执行轨迹 → 思考 → 工具 → 最终回答
                trace_container = st.empty()
                thinking_container = st.empty()
                tool_container = st.container()
                answer_container = st.empty()


                # 页面先立即显示：
                # Agent 已经收到任务并准备开始运行
                trace_lines.append(
                    "🚀 **自研 Agent 已启动，准备开始推理**"
                )

                render_agent_trace(
                    trace_container,
                    trace_lines,
                )

                # ====================================
                # 4. Streaming Agent
                # ====================================

                stream = run_local_agent_stream(
                    user_message=agent_prompt,
                    protocol_history=protocol_history,
                    thinking=thinking_enabled,
                    max_iterations=5,
                )

                for event in stream:
                    event_type = event["type"]

                    # =============================
                    # 本轮工具目录已经构建完成
                    # =============================
                    if event_type == "tool_catalog":

                        trace_lines.append(
                            "🧩 **工具目录已加载："
                            f"{event['native_count']} 个本地 Tool + "
                            f"{event['mcp_count']} 个 MCP Tool**"
                        )

                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                    # =============================
                    # 一轮 Agent 推理开始
                    # =============================
                    elif event_type == "round_start":
                        iteration = event["iteration"]
                        trace_lines.append(
                            f"🧠 **第 {iteration} 轮模型推理**"
                        )


                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                    # =============================
                    # Thinking
                    # =============================
                    elif event_type == "thinking":
                        thinking_text += event["content"]

                        if thinking_enabled:
                            thinking_container.markdown(
                                "### 🧠 思考过程\n\n" + thinking_text
                            )

                    # =============================
                    # 同一轮多个 Tool 将并行执行
                    # =============================
                    elif event_type == "tool_batch_start":

                        batch_count = event["count"]
                        batch_tools = ", ".join(
                            event["tools"]
                        )

                        trace_lines.append(
                            f"⚡ **并行工具批次开始：{batch_count} 个工具** "
                            f"`{batch_tools}`"
                        )

                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                    # =============================
                    # 同一轮并行 Tool 全部完成
                    # =============================
                    elif event_type == "tool_batch_done":

                        trace_lines.append(
                            f"🏁 **并行工具批次完成：{event['count']} 个工具**"
                        )

                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                    # =============================
                    # 模型决定调用工具
                    # =============================
                    elif event_type == "tool_call":
                        tool_name = event["name"]
                        arguments = event["arguments"]

                        parallel = event.get(
                            "parallel",
                            False,
                        )

                        batch_index = event.get(
                            "batch_index"
                        )

                        source = event.get(
                            "source",
                            "native",
                        )

                        source_icon = (
                            "🌐 MCP"
                            if source == "mcp"
                            else "🧰 本地"
                        )

                        if parallel:
                            trace_lines.append(
                                f"🔧 **并行任务 {batch_index}：{source_icon} · "
                                f"准备调用 `{tool_name}`**"
                            )
                        else:
                            trace_lines.append(
                                f"🔧 **{source_icon} · 准备调用 `{tool_name}`**"
                            )


                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                    # =============================
                    # 工具正式开始执行
                    # =============================
                    elif event_type == "tool_start":

                        source_label = (
                            "MCP"
                            if event.get("source") == "mcp"
                            else "本地"
                        )

                        if event.get("parallel"):
                            trace_lines.append(
                                f"⏳ 并行任务 {event.get('batch_index')}："
                                f"{source_label}工具 `{event['name']}` 开始执行"
                            )
                        else:
                            trace_lines.append(
                                f"⏳ {source_label}工具 `{event['name']}` 开始执行"
                            )


                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )
                    # =============================
                    # 工具执行完成
                    #
                    # 同时兼容：
                    # v1.3 新事件名 tool_result
                    # v1.2 旧事件名 tool
                    # =============================
                    elif event_type in ("tool_result", "tool"):
                        tool_event = event["tool"]
                        tool_events.append(tool_event)

                        result_data = tool_event.get(
                            "result",
                            {},
                        )


                        if (
                            isinstance(result_data, dict)
                            and result_data.get(
                                "success",
                                True,
                            )
                        ):

                            source_label = (
                                "MCP"
                                if tool_event.get("source") == "mcp"
                                else "本地"
                            )

                            trace_lines.append(
                                f"✅ {source_label}工具 `{tool_event['name']}` "
                                f"完成 · "
                                f"{tool_event['latency_ms']} ms"
                            )


                        else:

                            error_type = (
                                result_data.get(
                                    "error_type",
                                    "tool_error",
                                )
                                if isinstance(
                                    result_data,
                                    dict,
                                )
                                else "tool_error"
                            )


                            source_label = (
                                "MCP"
                                if tool_event.get("source") == "mcp"
                                else "本地"
                            )

                            trace_lines.append(
                                f"❌ {source_label}工具 `{tool_event['name']}` "
                                f"失败 · `{error_type}`"
                            )


                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                        # 工具已经完成，清掉“准备调用”的临时框。

                        # 如果模型在 Tool Call 前说了临时文字，
                        # 清掉它，最终答案会在下一轮重新流式输出。
                        reply_text = ""
                        answer_container.empty()

                        with tool_container:
                            render_tool_events([tool_event])

                    # =============================
                    # 模型正文 Streaming
                    # =============================
                    elif event_type == "content":

                        if not generation_trace_added:

                            trace_lines.append(
                                "🤖 **开始生成最终回答**"
                            )

                            render_agent_trace(
                                trace_container,
                                trace_lines,
                            )

                            generation_trace_added = True


                        reply_text += event[
                            "content"
                        ]


                        answer_container.markdown(
                            reply_text
                        )

                    # =============================
                    # Agent 完成
                    # =============================
                    elif event_type == "done":
                        reply = event["reply"]
                        tool_events = event["tools"]
                        turn_messages = event["turn_messages"]

                        # 保存这一轮完整 Agent Protocol。
                        add_agent_protocol_messages(
                            st.session_state.conversation_id,
                            turn_messages,
                        )
                        trace_lines.append(
                            "✅ **Agent 任务完成**"
                        )


                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                # ====================================
                # 5. Streaming 结束后的兜底
                # ====================================

                # 如果后端没有正常发出 done，
                # 但已经生成了正文，就使用当前累计文本。
                if not reply and reply_text:
                    reply = reply_text

                if not thinking_enabled:
                    thinking_container.empty()


            # 7. 保存 AI 回复

            # =================================



            if reply:

                # 普通聊天没有工具记录

                if mode == "普通聊天":

                    assistant_message = {

                        "role": "assistant",

                        "content": reply,

                        "tools": [],

                    }



                    st.session_state.messages.append(assistant_message)



                    add_message(

                        st.session_state.conversation_id,

                        "assistant",

                        reply,

                        [],

                    )



                # 两种 Agent 都保存 Tool Event

                else:

                    assistant_message = {

                        "role": "assistant",

                        "content": reply,

                        "tools": tool_events,

                    }



                    st.session_state.messages.append(assistant_message)



                    add_message(

                        st.session_state.conversation_id,

                        "assistant",

                        reply,

                        tool_events,

                    )



        # ====================================

        # HTTP 请求异常

        # ====================================



        except requests.RequestException as e:

            st.error(f"连接失败：{e}")



        # ====================================

        # 模型 / Agent 自己抛出的异常

        # ====================================



        except (ValueError, RuntimeError) as e:

            st.error(f"处理失败：{e}")
