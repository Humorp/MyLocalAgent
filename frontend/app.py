import json
import hashlib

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
    restart_mcp_connections,
    shutdown_mcp_connections,
)

from backend.rag_manager import (
    check_embedding_backend,
    clear_knowledge_base,
    delete_source as delete_rag_source,
    get_rag_status,
    ingest_uploaded_file as ingest_rag_file,
    list_sources as list_rag_sources,
)

from backend.web_bridge import (
    get_web_status,
)

from backend.knowledge_ingestion import (
    ingest_web_url,
    web_to_rag_enabled,
)

from backend.workflow_engine import (
    get_workflow_graph_text,
    run_workflow_stream,
)

from backend.multi_agent_engine import (
    get_multi_agent_graph_text,
    run_multi_agent_stream,
)

from backend.runtime_config import (
    get_app_version,
    get_model_settings,
    get_runtime_config,
    reload_runtime_config,
)
from backend.model_providers import (
    ModelProviderError,
    get_chat_provider,
    get_provider_summary,
    reset_provider_cache,
)
from backend.health_check import run_health_check
from backend.observability import (
    get_runtime_metrics,
    read_recent_events,
)
from backend.evaluation_engine import (
    get_eval_suites,
    get_suite_cases,
    list_reports as list_eval_reports,
    run_evaluation_suite,
)


RUNTIME_CONFIG = get_runtime_config()
MODEL_SETTINGS = get_model_settings()
MODEL_NAME = MODEL_SETTINGS["chat_model"]

# 页面配置

st.set_page_config(page_title="MyLocalAgent", page_icon="🤖", layout="centered")

init_db()

st.title("🤖 MyLocalAgent")

st.caption(
    f"{MODEL_NAME} | RTX 4090 | Local AI | "
    f"v{get_app_version()} | Chat Provider: {MODEL_SETTINGS['chat_provider']}"
)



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

            "Workflow 模式",

            "Multi-Agent 模式",

        ],

    )



    st.write("当前模型：")

    st.code(MODEL_NAME)



    thinking_enabled = st.toggle(

        "启用思考模式",

        value=False,

        help="控制普通聊天、自研 Agent、Workflow 生成节点，以及 Multi-Agent 的 Worker / Reviewer；Langflow Agent 的思考设置由 Langflow 内部模型配置决定。",

    )


    # ========================================
    # v1.12 Runtime Diagnostics
    # ========================================

    with st.expander("🩺 Runtime 诊断 / Observability"):

        runtime_config = get_runtime_config()
        runtime_metrics = get_runtime_metrics()

        st.caption(
            "v2.4：Agent Evaluation + Benchmark + Observability"
        )

        provider_summary = get_provider_summary()

        st.markdown("**当前运行配置**")
        st.code(
            f"chat_provider = {runtime_config['model']['chat_provider']}\n"
            f"embedding_provider = {runtime_config['model']['embedding_provider']}\n"
            f"chat_model = {runtime_config['model']['chat_model']}\n"
            f"embedding_model = {runtime_config['model']['embedding_model']}\n"
            f"agent.max_iterations = {runtime_config['agent']['max_iterations']}\n"
            f"agent.max_parallel_tools = {runtime_config['agent']['max_parallel_tools']}",
            language="text",
        )

        st.markdown("**Model Provider 状态**")
        st.json(provider_summary)

        env_overrides = runtime_config.get(
            "_meta", {}
        ).get(
            "environment_overrides", []
        )

        if env_overrides:
            st.caption(
                "环境变量覆盖："
                + ", ".join(env_overrides)
            )

        validation_errors = runtime_config.get(
            "_meta", {}
        ).get(
            "validation_errors", []
        )

        if validation_errors:
            st.error(
                "运行配置校验失败："
                + "；".join(validation_errors)
            )

        col_reload, col_health = st.columns(2)

        with col_reload:
            if st.button(
                "🔄 重载运行配置",
                use_container_width=True,
            ):
                reload_runtime_config()
                reset_provider_cache()
                st.session_state.pop(
                    "runtime_health",
                    None,
                )
                st.rerun()

        with col_health:
            if st.button(
                "🩺 运行 Health Check",
                use_container_width=True,
            ):
                st.session_state[
                    "runtime_health"
                ] = run_health_check()

        health = st.session_state.get(
            "runtime_health"
        )

        if health:
            if health.get("ok"):
                st.success("Runtime Health：整体正常")
            else:
                st.warning(
                    "Runtime Health：存在未就绪组件，展开 JSON 查看。"
                )

            st.json(health)

        st.markdown("**最近 Runtime 指标**")
        metric_col1, metric_col2 = st.columns(2)

        with metric_col1:
            st.metric(
                "记录事件",
                runtime_metrics["event_count"],
            )

        with metric_col2:
            st.metric(
                "错误事件",
                runtime_metrics["error_count"],
            )

        st.caption(
            "JSONL 日志："
            + runtime_metrics["log_path"]
        )

        recent_events = read_recent_events(8)

        if recent_events:
            with st.expander(
                "最近 8 条结构化事件",
                expanded=False,
            ):
                for item in reversed(
                    recent_events
                ):
                    trace_text = (
                        item.get("trace_id")
                        or "-"
                    )
                    st.code(
                        f"{item.get('event')} | "
                        f"{item.get('component')} | "
                        f"{item.get('status')} | "
                        f"trace={trace_text} | "
                        f"{item.get('duration_ms')} ms",
                        language="text",
                    )


    # ========================================
    # v2.4 Agent Evaluation / Benchmark
    # ========================================

    with st.expander("📊 Agent Evaluation / Benchmark"):

        eval_config = get_runtime_config().get(
            "evaluation",
            {},
        )
        eval_suites = get_eval_suites()
        suite_names = list(eval_suites.keys())

        st.caption(
            "v2.4：用固定测试题自动检查 Tool 选择、参数执行、"
            "答案规则、并行调用、耗时与回归变化。"
        )

        if not suite_names:
            st.warning(
                "没有找到评测套件，请检查 config/eval_cases.json。"
            )
        else:
            default_suite = str(
                eval_config.get(
                    "default_suite",
                    suite_names[0],
                )
            )
            try:
                default_index = suite_names.index(
                    default_suite
                )
            except ValueError:
                default_index = 0

            selected_suite = st.selectbox(
                "评测套件",
                suite_names,
                index=default_index,
                key="evaluation_suite_name",
            )

            suite_info = eval_suites.get(
                selected_suite,
                {},
            )
            if isinstance(suite_info, dict):
                st.caption(
                    str(
                        suite_info.get(
                            "description",
                            "",
                        )
                    )
                )

            selected_cases = get_suite_cases(
                selected_suite
            )
            st.write(
                f"本套件：{len(selected_cases)} 个 Case"
            )
            for case in selected_cases:
                st.code(
                    f"{case.get('id')} | "
                    f"{case.get('name', '')}",
                    language="text",
                )

            use_llm_judge = st.toggle(
                "启用 LLM-as-a-Judge",
                value=bool(
                    eval_config.get(
                        "judge_enabled_by_default",
                        False,
                    )
                ),
                help=(
                    "关闭时只做可重复的规则评分；开启后，"
                    "每个 Case 会额外调用一次模型作为评审，"
                    "因此更慢，也会引入模型主观性。"
                ),
                key="evaluation_use_llm_judge",
            )

            if st.button(
                "▶ 运行评测套件",
                use_container_width=True,
                key="run_agent_evaluation",
            ):
                try:
                    with st.spinner(
                        "正在运行 Agent Benchmark；"
                        "core 套件会连续执行多个完整 Agent 任务……"
                    ):
                        st.session_state[
                            "evaluation_report"
                        ] = run_evaluation_suite(
                            selected_suite,
                            use_llm_judge=use_llm_judge,
                            save=True,
                        )
                except Exception as exc:
                    st.error(
                        f"评测运行失败：{exc}"
                    )

            eval_report = st.session_state.get(
                "evaluation_report"
            )

            if eval_report:
                summary = eval_report.get(
                    "summary",
                    {},
                )

                st.markdown("**本次评测结果**")
                c1, c2 = st.columns(2)
                with c1:
                    st.metric(
                        "通过率",
                        f"{summary.get('pass_rate', 0)}%",
                    )
                    st.metric(
                        "平均分",
                        summary.get(
                            "average_score",
                            0,
                        ),
                    )
                with c2:
                    st.metric(
                        "Tool 成功率",
                        f"{summary.get('tool_success_rate', 0)}%",
                    )
                    st.metric(
                        "平均轮数",
                        summary.get(
                            "average_iterations",
                            0,
                        ),
                    )

                for result in eval_report.get(
                    "results",
                    [],
                ):
                    icon = (
                        "✅"
                        if result.get("passed")
                        else "❌"
                    )
                    with st.expander(
                        f"{icon} {result.get('name')} · "
                        f"{result.get('final_score', 0)} 分",
                        expanded=False,
                    ):
                        st.write(
                            "实际 Tool：",
                            result.get(
                                "actual_tools",
                                [],
                            ),
                        )
                        st.write(
                            "轮数：",
                            result.get(
                                "iterations",
                                0,
                            ),
                            "｜耗时：",
                            f"{result.get('duration_ms', 0)} ms",
                        )
                        st.markdown("**最终回答**")
                        st.write(
                            result.get(
                                "reply",
                                "",
                            )
                        )
                        st.markdown("**规则评分**")
                        st.json(
                            result.get(
                                "scoring",
                                {},
                            )
                        )
                        if result.get(
                            "llm_judge"
                        ):
                            st.markdown(
                                "**LLM Judge**"
                            )
                            st.json(
                                result[
                                    "llm_judge"
                                ]
                            )

                report_json = json.dumps(
                    eval_report,
                    ensure_ascii=False,
                    indent=2,
                )
                st.download_button(
                    "⬇ 导出本次评测 JSON",
                    data=report_json,
                    file_name=(
                        f"evaluation_{eval_report.get('suite', 'suite')}.json"
                    ),
                    mime="application/json",
                    use_container_width=True,
                    key="download_eval_report",
                )

            recent_eval_reports = list_eval_reports(
                int(
                    eval_config.get(
                        "recent_reports",
                        5,
                    )
                )
            )
            if recent_eval_reports:
                st.markdown("**最近评测记录**")
                for item in recent_eval_reports[:5]:
                    summary = item.get(
                        "summary",
                        {},
                    )
                    st.caption(
                        f"{item.get('name')} · "
                        f"{item.get('suite')} · "
                        f"通过率 {summary.get('pass_rate', 0)}% · "
                        f"平均分 {summary.get('average_score', 0)}"
                    )


    # ========================================
    # Workflow / State Machine
    # ========================================

    with st.expander("🧩 Workflow 状态机"):

        st.caption(
            "v1.10：State + Node + Edge + Conditional Routing"
        )

        st.code(
            get_workflow_graph_text(),
            language="text",
        )

        st.caption(
            "Agent 模式：LLM 每轮决定下一步；"
            "Workflow 模式：代码提前规定允许经过的节点和边。"
        )


    # ========================================
    # Multi-Agent Orchestration
    # ========================================

    with st.expander("👥 Multi-Agent 协作架构"):

        st.caption(
            "v1.11：Planner + Specialized Workers + Reviewer + Parallel Orchestration"
        )

        st.code(
            get_multi_agent_graph_text(),
            language="text",
        )

        st.caption(
            "当前多个角色仍可共用同一个本地 Qwen 模型；"
            "Multi-Agent 的关键是角色、上下文、职责和消息流彼此分离。"
        )


    # ========================================
    # RAG 知识库
    # ========================================

    with st.expander("📚 RAG 知识库"):

        rag_status = get_rag_status()

        st.caption(
            "v2.3：文件 / 已确认网页 → Chunk → Embedding → SQLite Vector Store → Retrieval → Qwen"
        )

        st.caption(
            "Embedding 模型："
            + rag_status["embedding_model"]
        )

        st.caption(
            f"当前索引：{rag_status['source_count']} 个文档 · "
            f"{rag_status['chunk_count']} 个 Chunk"
        )

        st.caption(
            "Chunk："
            f"{rag_status['chunk_size']} 字符 · "
            f"Overlap {rag_status['chunk_overlap']} 字符"
        )

        if st.button(
            "🧪 检测 Embedding 模型",
            use_container_width=True,
        ):

            with st.spinner(
                "正在调用 Embedding Model Provider..."
            ):
                embedding_status = (
                    check_embedding_backend()
                )

            if embedding_status["ok"]:
                st.success(
                    "Embedding 可用 · "
                    f"维度 {embedding_status['dimension']}"
                )
            else:
                st.error(
                    "Embedding 不可用："
                    + embedding_status.get(
                        "error",
                        "未知错误",
                    )
                )

        rag_upload = st.file_uploader(
            "加入知识库（TXT / MD / CSV / PDF）",
            type=[
                "txt",
                "md",
                "csv",
                "pdf",
            ],
            key="rag_knowledge_upload",
        )

        if st.button(
            "📥 建立 / 更新 RAG 索引",
            use_container_width=True,
            disabled=(rag_upload is None),
        ):

            try:
                with st.spinner(
                    "正在提取文本、切块并生成 Embedding..."
                ):
                    result = ingest_rag_file(
                        rag_upload
                    )

                if result.get(
                    "already_exists"
                ):
                    st.info(
                        "该文件已经存在于知识库中，"
                        "没有重复建立索引。"
                    )
                else:
                    st.success(
                        f"已索引 {result['file_name']} · "
                        f"{result['chunk_count']} 个 Chunk"
                    )

                st.rerun()

            except Exception as e:
                st.error(
                    "RAG 索引失败："
                    + str(e)
                )

        rag_sources = list_rag_sources()

        if rag_sources:
            st.markdown("**已索引文档**")

            for source in rag_sources:
                col_info, col_delete = st.columns(
                    [4, 1]
                )

                with col_info:
                    source_kind = source.get(
                        "source_kind",
                        "file",
                    )

                    if source_kind == "web":
                        display_title = (
                            source.get("source_title")
                            or source["file_name"]
                        )
                        st.write(
                            f"🌐 {display_title}"
                        )
                        if source.get("source_url"):
                            st.caption(
                                f"来源：{source['source_url']}"
                            )
                    else:
                        st.write(
                            f"📄 {source['file_name']}"
                        )

                    st.caption(
                        f"{source['chunk_count']} Chunk · "
                        f"{source['file_size'] / 1024:.1f} KB · "
                        f"{source['embedding_model']}"
                    )

                with col_delete:
                    if st.button(
                        "删除",
                        key=(
                            f"delete_rag_source_{source['id']}"
                        ),
                    ):
                        delete_rag_source(
                            source["id"]
                        )
                        st.rerun()

            if st.button(
                "🗑 清空 RAG 知识库",
                use_container_width=True,
            ):
                clear_knowledge_base()
                st.rerun()

        else:
            st.caption(
                "知识库还没有文档。先加入一个 TXT / MD / CSV / PDF。"
            )



    # ========================================
    # Web Search / Browser
    # ========================================

    with st.expander("🌐 Web Search / Browser"):

        web_status = get_web_status()

        st.caption(
            "v2.3：Web Search → Browser Fetch → 用户确认 → RAG 长期知识"
        )

        if web_status["enabled"]:
            st.success("Web Tool 已启用")
        else:
            st.warning("Web Tool 已在 runtime.json 中禁用")

        st.caption(
            f"Search Backend：{web_status['search_backend']} · "
            f"默认区域：{web_status['region']}"
        )

        st.caption(
            f"默认返回：{web_status['default_max_results']} 条 · "
            f"Browser 最大正文：{web_status['max_page_chars']} 字符"
        )

        if web_status["ddgs_installed"]:
            st.write("✅ DDGS Search 已安装")
        else:
            st.error("❌ 缺少 ddgs：web_search 暂不可用")

        if (
            web_status["bs4_installed"]
            and web_status["requests_installed"]
        ):
            st.write("✅ Browser Fetch 依赖已安装")
        else:
            st.error(
                "❌ Browser Fetch 缺少 beautifulsoup4 / requests"
            )

        if not (
            web_status["ddgs_installed"]
            and web_status["bs4_installed"]
            and web_status["requests_installed"]
        ):
            st.code(
                r'powershell -ExecutionPolicy Bypass -File ".\scripts\install_web_tools.ps1"',
                language="powershell",
            )

        st.caption(
            "安全限制：Browser Tool 只允许公开 http/https 地址，"
            "会阻止 localhost、回环地址和私有网段。"
        )

        st.divider()
        st.markdown("**🧠 Web → RAG 知识沉淀**")
        st.caption(
            "网页不会因为 Agent 浏览过就自动进入知识库。"
            "只有你明确点击保存后，系统才会重新抓取、切块、Embedding 并写入 RAG。"
        )

        web_rag_url = st.text_input(
            "直接保存一个公开网页 URL",
            key="web_to_rag_manual_url",
            placeholder="https://example.com/article",
        )

        can_save_web = (
            web_to_rag_enabled()
            and web_status["bs4_installed"]
            and web_status["requests_installed"]
            and bool(web_rag_url.strip())
        )

        if st.button(
            "📥 抓取并保存到 RAG",
            use_container_width=True,
            disabled=(not can_save_web),
            key="web_to_rag_manual_save",
        ):
            try:
                with st.spinner(
                    "正在安全抓取网页、切块并生成 Embedding..."
                ):
                    save_result = ingest_web_url(
                        web_rag_url.strip()
                    )

                if save_result.get("success"):
                    if save_result.get("already_exists"):
                        st.info(
                            "该网页当前版本已经存在于 RAG 中，没有重复写入。"
                        )
                    else:
                        st.success(
                            f"已保存：{save_result.get('web_title', '网页')} · "
                            f"{save_result.get('chunk_count', 0)} 个 Chunk"
                        )
                else:
                    st.error(
                        save_result.get(
                            "error",
                            "Web → RAG 保存失败",
                        )
                    )
            except Exception as exc:
                st.error(
                    "Web → RAG 保存失败：" + str(exc)
                )


    # ========================================
    # MCP 状态
    # ========================================

    with st.expander("🔌 MCP 状态"):

        mcp_status = get_mcp_status()

        if mcp_status["sdk_installed"]:

            st.success("MCP Python SDK 已安装")

            st.caption(
                "运行模式：Host 长期维护 MCP Client connection"
            )

            st.caption(
                "v1.8：支持 stdio + Streamable HTTP；Bearer Secret 仅从环境变量读取"
            )

            st.caption(
                "配置文件："
                + mcp_status.get(
                    "config_path",
                    "未知",
                )
            )

            if mcp_status.get("config_error"):
                st.warning(
                    "MCP 配置文件读取失败，当前使用回退配置："
                    + mcp_status["config_error"]
                )

            servers = mcp_status.get(
                "servers",
                {},
            )

            if servers:
                st.markdown("**MCP Servers / Client Connections**")

                for server_name, server_info in servers.items():

                    enabled = server_info.get(
                        "enabled",
                        False,
                    )

                    connected = server_info.get(
                        "connected",
                        False,
                    )

                    if not enabled:
                        icon = "⚪"
                        state_text = "已禁用"

                    elif connected and server_info.get("ok") is True:
                        icon = "🟢"
                        state_text = (
                            "长连接在线 · "
                            f"{server_info.get('tool_count', 0)} 个 Tool"
                        )

                    elif server_info.get("ok") is False:
                        icon = "❌"
                        state_text = "连接 / Discovery 失败"

                    else:
                        icon = "🟡"
                        state_text = "尚未建立连接 / 等待 Discovery"

                    st.markdown(
                        f"{icon} **{server_name}** — {state_text}"
                    )

                    transport_name = server_info.get(
                        "transport",
                        "unknown",
                    )
                    server_url = server_info.get(
                        "url"
                    )
                    auth_type = server_info.get(
                        "auth_type",
                        "none",
                    )
                    credential_env = server_info.get(
                        "credential_env"
                    )
                    credential_available = server_info.get(
                        "credential_available"
                    )

                    transport_line = (
                        f"传输：{transport_name}"
                    )

                    if server_url:
                        transport_line += (
                            f" · Endpoint：{server_url}"
                        )

                    st.caption(
                        transport_line
                    )

                    if auth_type != "none":
                        credential_state = (
                            "✅ 已从环境变量加载"
                            if credential_available
                            else "❌ 环境变量缺失"
                        )

                        st.caption(
                            "鉴权："
                            f"{auth_type} · "
                            f"Secret：{credential_env or '未配置'} · "
                            f"{credential_state}"
                        )

                    connection_id = server_info.get(
                        "connection_id"
                    )

                    if connection_id:
                        st.caption(
                            "连接 ID："
                            f"{connection_id} · "
                            "协议："
                            f"{server_info.get('protocol_version') or '未知'} · "
                            "tools/list："
                            f"{server_info.get('list_count', 0)} 次 · "
                            "tools/call："
                            f"{server_info.get('call_count', 0)} 次 · "
                            "重连："
                            f"{server_info.get('reconnect_count', 0)} 次"
                        )

                    if server_info.get("error"):
                        st.caption(
                            "错误："
                            + server_info["error"]
                        )

            cached_tools = mcp_status.get(
                "cached_tools",
                [],
            )

            if cached_tools:
                st.caption("已发现 MCP Tools")
                st.code("\n".join(cached_tools))

            if mcp_status.get(
                "last_discovery_error"
            ):
                st.warning(
                    "部分 MCP Server Discovery 失败："
                    + mcp_status[
                        "last_discovery_error"
                    ]
                )

            if st.button(
                "🔄 重新读取配置并刷新 MCP 工具",
                use_container_width=True,
            ):

                schemas = refresh_mcp_tools()
                status_after = get_mcp_status()

                if schemas:
                    st.success(
                        f"当前共发现 {len(schemas)} 个 MCP Tool；连接已重建"
                    )

                    if status_after.get(
                        "last_discovery_error"
                    ):
                        st.warning(
                            "部分 Server 仍然失败："
                            + status_after[
                                "last_discovery_error"
                            ]
                        )

                else:
                    st.error(
                        status_after.get(
                            "last_discovery_error"
                        )
                        or "没有发现 MCP Tool"
                    )

                st.rerun()

            if st.button(
                "♻️ 仅重建 MCP 长连接",
                use_container_width=True,
            ):

                schemas = restart_mcp_connections()

                if schemas:
                    st.success(
                        f"MCP Client connection 已重建，共 {len(schemas)} 个 Tool"
                    )
                else:
                    st.warning(
                        "连接已重建，但当前没有发现 MCP Tool"
                    )

                st.rerun()

            if st.button(
                "⏹ 断开全部 MCP 连接",
                use_container_width=True,
            ):

                shutdown_mcp_connections()
                st.info(
                    "全部 MCP Client connection 已断开；下一次使用 MCP 时会自动重新连接。"
                )
                st.rerun()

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

        elif source == "rag":

            title += " · 📚RAG"

        elif source == "web":

            title += " · 🌍WEB"

        workflow_node = tool.get("workflow_node")

        if workflow_node:

            title += f" · 🧩{workflow_node}"

        agent_role = tool.get("agent_role")

        if agent_role:

            title += f" · 👤{agent_role}"



        # ------------------------------

        # 显示 Tool Call

        # ------------------------------



        with st.expander(title):

            if source == "mcp":
                source_label = "MCP Server"
            elif source == "rag":
                source_label = "RAG Retriever"
            elif source == "web":
                source_label = "Web Search / Browser"
            else:
                source_label = "Native Tool"

            st.caption(
                f"状态：{status} · 来源：{source_label}"
            )



            st.markdown("**输入参数**")



            st.json(inputs)



            st.markdown("**工具输出**")



            st.json(outputs)

            # --------------------------------
            # v2.3：Browser 页面 -> RAG
            # --------------------------------
            if (
                source == "web"
                and name == "fetch_web_page"
                and isinstance(outputs, dict)
                and outputs.get("success")
                and outputs.get("final_url")
            ):
                st.divider()
                st.caption(
                    "这个网页目前只参与本轮回答。"
                    "如果以后还想离线检索它，可以明确保存到 RAG。"
                )

                final_url = outputs["final_url"]
                key_seed = (
                    f"{st.session_state.get('conversation_id', '')}|"
                    f"{tool.get('tool_call_id', '')}|"
                    f"{tool.get('iteration', '')}|"
                    f"{tool.get('batch_index', '')}|"
                    f"{tool.get('latency_ms', '')}|"
                    f"{final_url}"
                )
                save_key = hashlib.sha1(
                    key_seed.encode("utf-8")
                ).hexdigest()[:16]

                if st.button(
                    "📥 保存此网页到 RAG 知识库",
                    key=f"save_web_rag_{save_key}",
                    use_container_width=True,
                ):
                    try:
                        with st.spinner(
                            "正在重新抓取完整正文并写入 RAG..."
                        ):
                            save_result = ingest_web_url(
                                final_url
                            )

                        if save_result.get("success"):
                            if save_result.get("already_exists"):
                                st.info(
                                    "这个网页当前版本已经在知识库中。"
                                )
                            else:
                                st.success(
                                    f"已保存到 RAG："
                                    f"{save_result.get('web_title', final_url)} · "
                                    f"{save_result.get('chunk_count', 0)} 个 Chunk"
                                )
                        else:
                            st.error(
                                save_result.get(
                                    "error",
                                    "保存失败",
                                )
                            )
                    except Exception as exc:
                        st.error(
                            "保存网页到 RAG 失败：" + str(exc)
                        )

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


def render_workflow_trace(
    container,
    trace_lines,
):

    if not trace_lines:
        return

    trace_text = "\n\n".join(
        trace_lines
    )

    container.markdown(
        "### 🧩 Workflow 执行轨迹\n\n"
        + trace_text
    )



def render_multi_agent_trace(
    container,
    trace_lines,
):

    if not trace_lines:
        return

    trace_text = "\n\n".join(
        trace_lines
    )

    container.markdown(
        "### 👥 Multi-Agent 执行轨迹\n\n"
        + trace_text
    )



for message in st.session_state.messages:

    with st.chat_message(message["role"]):

        tools = message.get("tools", [])



        if tools:

            render_tool_events(tools)



        st.markdown(message["content"])





# 6. 定义 Ollama API 调用函数

def ask_model(messages, thinking):
    """普通聊天也统一走 ModelProvider，而不是直接调用 Ollama。"""

    provider = get_chat_provider()

    for event in provider.stream_chat(
        messages=messages,
        tools=None,
        thinking=thinking,
    ):
        if event.get("type") == "content":
            content = event.get(
                "content",
                "",
            )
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
    # 1. 防止“首轮模型加载时再次点击发送”造成重复 user 消息
    # ====================================
    #
    # 如果上一条已经是完全相同的 user 消息，说明上一轮很可能在
    # Provider 冷启动 / 页面 rerun 时被中断。此时复用那条待完成消息，
    # 不再向 session_state 和 SQLite 追加第二份。
    last_message = (
        st.session_state.messages[-1]
        if st.session_state.messages
        else None
    )

    resume_pending_turn = bool(
        isinstance(last_message, dict)
        and last_message.get("role") == "user"
        and last_message.get("content") == prompt
    )

    if not resume_pending_turn:
        st.session_state.messages.append(
            {
                "role": "user",
                "content": prompt,
            }
        )

        add_message(
            st.session_state.conversation_id,
            "user",
            prompt,
            [],
        )



    # ====================================

    # 3. 第一条消息自动作为标题

    # ====================================



    if (
        not resume_pending_turn
        and len(st.session_state.messages) == 1
    ):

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
            # ====================================
            # Direct llama.cpp 冷启动提示 / 预热
            # ====================================
            # 日常默认已经切回 Ollama；只有显式选择 llama_cpp 时才执行。
            active_provider = get_chat_provider()

            if active_provider.provider_name == "llama_cpp":
                provider_health = active_provider.health()

                if not provider_health.get("loaded", False):
                    with st.status(
                        "🧠 首次使用 Direct llama.cpp：正在加载 GGUF 到模型运行时...",
                        expanded=True,
                    ) as model_status:
                        st.write(
                            "这是当前进程第一次加载大模型，可能需要几十秒；"
                            "请不要重复点击发送。"
                        )

                        preload = getattr(active_provider, "preload", None)
                        if callable(preload):
                            preload_result = preload()
                            st.write(
                                f"模型加载完成：{preload_result.get('load_ms', 0)} ms"
                            )

                        model_status.update(
                            label="✅ Direct llama.cpp 模型已加载",
                            state="complete",
                            expanded=False,
                        )

            # 普通 Chat 使用最近 12 条消息
            recent_messages = st.session_state.messages[-12:]



            # =================================

            # 模式一：普通聊天

            # =================================



            if mode == "普通聊天":

                reply = st.write_stream(

                    ask_model(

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
                    max_iterations=int(
                        RUNTIME_CONFIG["agent"]["max_iterations"]
                    ),
                )

                for event in stream:
                    event_type = event["type"]

                    # =============================
                    # v1.12 Runtime Trace ID
                    # =============================
                    if event_type == "runtime_trace":
                        trace_lines.append(
                            f"🪪 **Trace ID：`{event['trace_id']}`**"
                        )

                        render_agent_trace(
                            trace_container,
                            trace_lines,
                        )

                    # =============================
                    # 本轮工具目录已经构建完成
                    # =============================
                    elif event_type == "tool_catalog":

                        trace_lines.append(
                            "🧩 **工具目录已加载："
                            f"{event['native_count']} 个本地 Tool + "
                            f"{event.get('rag_count', 0)} 个 RAG Tool + "
                            f"{event.get('web_count', 0)} 个 Web Tool + "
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

                        if source == "mcp":
                            source_icon = "🌐 MCP"
                        elif source == "rag":
                            source_icon = "📚 RAG"
                        elif source == "web":
                            source_icon = "🌍 Web"
                        else:
                            source_icon = "🧰 本地"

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

                        event_source = event.get(
                            "source",
                            "native",
                        )

                        if event_source == "mcp":
                            source_label = "MCP"
                        elif event_source == "rag":
                            source_label = "RAG"
                        elif event_source == "web":
                            source_label = "Web"
                        else:
                            source_label = "本地"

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

                            tool_source = tool_event.get(
                                "source",
                                "native",
                            )

                            if tool_source == "mcp":
                                source_label = "MCP"
                            elif tool_source == "rag":
                                source_label = "RAG"
                            elif tool_source == "web":
                                source_label = "Web"
                            else:
                                source_label = "本地"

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


                            tool_source = tool_event.get(
                                "source",
                                "native",
                            )

                            if tool_source == "mcp":
                                source_label = "MCP"
                            elif tool_source == "rag":
                                source_label = "RAG"
                            elif tool_source == "web":
                                source_label = "Web"
                            else:
                                source_label = "本地"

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
                            "✅ **Agent 任务完成** · "
                            f"{event.get('duration_ms', 0)} ms · "
                            f"Trace `{event.get('trace_id', '-')}`"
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


            # =================================
            # 模式四：Workflow / State Machine
            # =================================

            elif mode == "Workflow 模式":

                workflow_history = (
                    st.session_state.messages[:-1]
                )[-12:]

                workflow_files = [
                    file_info["relative_path"]
                    for file_info in uploaded_files
                ]

                workflow_trace_lines = []
                workflow_reply_text = ""
                workflow_thinking_text = ""
                tool_events = []

                workflow_trace_container = st.empty()
                workflow_thinking_container = st.empty()
                workflow_tool_container = st.container()
                workflow_answer_container = st.empty()

                stream = run_workflow_stream(
                    user_message=prompt,
                    conversation_files=workflow_files,
                    history=workflow_history,
                    thinking=thinking_enabled,
                )

                for event in stream:
                    event_type = event["type"]

                    if event_type == "workflow_start":
                        workflow_trace_lines.append(
                            "🚦 **Workflow 启动** · "
                            f"ID `{event['workflow_id']}`"
                        )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                    elif event_type == "workflow_node_start":
                        workflow_trace_lines.append(
                            f"🧱 **Node：`{event['node']}`** "
                            f"— {event['label']}"
                        )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                    elif event_type == "workflow_route":
                        route_label = {
                            "rag": "RAG 分支",
                            "csv": "CSV 分支",
                            "general": "General 分支",
                        }.get(
                            event["route"],
                            event["route"],
                        )

                        workflow_trace_lines.append(
                            f"🔀 **Conditional Edge → {route_label}**  "
                            f"\n原因：{event['reason']}"
                        )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                    elif event_type == "workflow_transition":
                        workflow_trace_lines.append(
                            f"➡️ `{event['from']}` → `{event['to']}`"
                        )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                    elif event_type == "workflow_tool_start":
                        source = event.get(
                            "source",
                            "native",
                        )
                        source_label = (
                            "📚 RAG"
                            if source == "rag"
                            else "🧰 Native"
                        )

                        workflow_trace_lines.append(
                            f"⏳ **{source_label} Tool："
                            f"`{event['name']}` 开始执行**"
                        )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                    elif event_type == "workflow_tool_result":
                        tool_event = event["tool"]
                        tool_events.append(
                            tool_event
                        )

                        result_data = tool_event.get(
                            "result",
                            {},
                        )
                        success = (
                            isinstance(result_data, dict)
                            and result_data.get(
                                "success",
                                True,
                            )
                        )

                        if success:
                            workflow_trace_lines.append(
                                f"✅ Tool `{tool_event['name']}` 完成 · "
                                f"{tool_event['latency_ms']} ms"
                            )
                        else:
                            workflow_trace_lines.append(
                                f"❌ Tool `{tool_event['name']}` 执行失败"
                            )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                        with workflow_tool_container:
                            render_tool_events(
                                [tool_event]
                            )

                    elif event_type == "workflow_thinking":
                        workflow_thinking_text += event[
                            "content"
                        ]

                        if thinking_enabled:
                            workflow_thinking_container.markdown(
                                "### 🧠 Workflow 生成节点思考\n\n"
                                + workflow_thinking_text
                            )

                    elif event_type == "workflow_content":
                        if event.get("replace"):
                            workflow_reply_text = event[
                                "content"
                            ]
                        else:
                            workflow_reply_text += event[
                                "content"
                            ]

                        workflow_answer_container.markdown(
                            workflow_reply_text
                        )

                    elif event_type == "workflow_validation":
                        if event["passed"]:
                            workflow_trace_lines.append(
                                "✅ **validate_output：通过**  "
                                f"\n{event['note']}"
                            )
                        else:
                            workflow_trace_lines.append(
                                "❌ **validate_output：未通过**  "
                                f"\n{event['note']}"
                            )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                    elif event_type == "workflow_done":
                        reply = event["reply"]
                        tool_events = event["tools"]
                        state_summary = event["state"]

                        workflow_trace_lines.append(
                            "🏁 **END · Workflow 完成** · "
                            f"{event.get('duration_ms', 0)} ms  "
                            f"\nRoute：`{state_summary['route']}` · "
                            f"Validation：`{state_summary['validation_passed']}`"
                        )

                        render_workflow_trace(
                            workflow_trace_container,
                            workflow_trace_lines,
                        )

                if not reply and workflow_reply_text:
                    reply = workflow_reply_text

                if not thinking_enabled:
                    workflow_thinking_container.empty()


            # =================================
            # 模式五：Multi-Agent
            # =================================

            elif mode == "Multi-Agent 模式":

                multi_history = (
                    st.session_state.messages[:-1]
                )[-12:]

                multi_files = [
                    file_info["relative_path"]
                    for file_info in uploaded_files
                ]

                multi_trace_lines = []
                multi_reply_text = ""
                multi_thinking_text = ""
                tool_events = []

                multi_trace_container = st.empty()
                multi_thinking_container = st.empty()
                multi_tool_container = st.container()
                multi_answer_container = st.empty()

                stream = run_multi_agent_stream(
                    user_message=prompt,
                    conversation_files=multi_files,
                    history=multi_history,
                    thinking=thinking_enabled,
                )

                for event in stream:
                    event_type = event["type"]

                    if event_type == "multi_agent_start":
                        multi_trace_lines.append(
                            "🚀 **Multi-Agent Orchestrator 启动** · "
                            f"Run ID `{event['run_id']}`"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "planner_start":
                        multi_trace_lines.append(
                            "🧠 **Planner 开始分析任务并分工**"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "planner_done":
                        plan = event["plan"]
                        task_lines = []

                        for task in plan.get("tasks", []):
                            task_lines.append(
                                f"- `{task['id']}` → **{task['agent']}**："
                                f"{task['instruction']}"
                            )

                        plan_source = (
                            "LLM Planner"
                            if event.get("source") == "llm"
                            else "Fallback Planner"
                        )

                        multi_trace_lines.append(
                            "📋 **Planner 完成** · "
                            f"来源：`{plan_source}`  "
                            f"\n原因：{plan.get('reason', '')}  "
                            + (
                                "\n" + "\n".join(task_lines)
                                if task_lines
                                else ""
                            )
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "worker_batch_start":
                        parallel_text = (
                            "并行调度"
                            if event.get("parallel")
                            else "单 Worker 执行"
                        )
                        multi_trace_lines.append(
                            f"⚡ **Worker 阶段开始：{event['count']} 个任务 · {parallel_text}**"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "worker_start":
                        task = event["task"]
                        multi_trace_lines.append(
                            f"👤 **{event['label']} 启动** · "
                            f"`{task['id']}`  "
                            f"\n任务：{task['instruction']}"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "worker_tool_start":
                        source_label = (
                            "📚 RAG"
                            if event.get("source") == "rag"
                            else "🧰 Native"
                        )
                        multi_trace_lines.append(
                            f"⏳ **{event['agent']} · {source_label} Tool "
                            f"`{event['name']}` 开始执行**"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "worker_tool_result":
                        tool_event = event["tool"]
                        tool_events.append(tool_event)

                        result_data = tool_event.get(
                            "result",
                            {},
                        )
                        success = (
                            isinstance(result_data, dict)
                            and result_data.get("success", True)
                        )

                        if success:
                            multi_trace_lines.append(
                                f"✅ **{event['agent']} 的 Tool "
                                f"`{tool_event['name']}` 完成 · "
                                f"{tool_event['latency_ms']} ms**"
                            )
                        else:
                            multi_trace_lines.append(
                                f"❌ **{event['agent']} 的 Tool "
                                f"`{tool_event['name']}` 失败**"
                            )

                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                        with multi_tool_container:
                            render_tool_events(
                                [tool_event]
                            )

                    elif event_type == "worker_done":
                        if event["success"]:
                            multi_trace_lines.append(
                                f"✅ **{event['label']} 完成子任务**"
                            )
                        else:
                            multi_trace_lines.append(
                                f"❌ **{event['label']} 子任务失败** · "
                                f"{event.get('error') or 'unknown error'}"
                            )

                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "worker_batch_done":
                        multi_trace_lines.append(
                            f"🏁 **Worker 阶段完成：{event['count']} 个任务已收束**"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "reviewer_start":
                        multi_trace_lines.append(
                            "🧐 **Reviewer 开始审查 Worker 结果并生成最终答案**"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                    elif event_type == "reviewer_thinking":
                        multi_thinking_text += event["content"]

                        if thinking_enabled:
                            multi_thinking_container.markdown(
                                "### 🧠 Reviewer 思考过程\n\n"
                                + multi_thinking_text
                            )

                    elif event_type == "reviewer_content":
                        multi_reply_text += event["content"]
                        multi_answer_container.markdown(
                            multi_reply_text
                        )

                    elif event_type == "multi_agent_done":
                        reply = event["reply"]
                        tool_events = event["tools"]
                        state_summary = event["state"]

                        multi_trace_lines.append(
                            "✅ **Multi-Agent 任务完成** · "
                            f"{event.get('duration_ms', 0)} ms  "
                            f"\nPlanner：`{state_summary['plan_source']}` · "
                            f"Workers：`{', '.join(state_summary['worker_agents'])}`"
                        )
                        render_multi_agent_trace(
                            multi_trace_container,
                            multi_trace_lines,
                        )

                if not reply and multi_reply_text:
                    reply = multi_reply_text

                if not thinking_enabled:
                    multi_thinking_container.empty()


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



                # Agent / Workflow / Multi-Agent 模式都保存 Tool Event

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



        except ModelProviderError as e:

            st.error(f"模型 Provider 连接失败：{e}")



        # ====================================

        # 模型 / Agent 自己抛出的异常

        # ====================================



        except (ValueError, RuntimeError) as e:

            st.error(f"处理失败：{e}")
