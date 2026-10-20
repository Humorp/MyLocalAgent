import json
import sqlite3
import uuid

from pathlib import Path


# ==============================
# 1. 数据库文件路径
# ==============================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"

DB_PATH = DATA_DIR / "my_local_agent.db"


# ==============================
# 2. 初始化数据库
# ==============================

def init_db():

    # 如果 data 文件夹不存在，就创建。
    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    # 连接 SQLite。
    #
    # 如果数据库文件不存在，
    # sqlite3 会自动创建它。
    with sqlite3.connect(DB_PATH) as conn:

        # 创建 conversations 表。
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 创建 messages 表。
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                tools_json TEXT NOT NULL DEFAULT '[]',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
            )
            """
        )

        # 自研 Agent 的完整协议消息
        # ====================================

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS agent_protocol (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                message_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(id)
            )
            """
        )
        conn.commit()


# ==============================
# 3. 创建新对话
# ==============================

def create_conversation(
    title="新对话",
):

    conversation_id = str(
        uuid.uuid4()
    )

    with sqlite3.connect(DB_PATH) as conn:

        conn.execute(
            """
            INSERT INTO conversations (
                id,
                title
            )
            VALUES (?, ?)
            """,
            (
                conversation_id,
                title,
            ),
        )

        conn.commit()

    return conversation_id


# ==============================
# 4. 获取所有对话
# ==============================

def get_conversations():

    with sqlite3.connect(DB_PATH) as conn:

        # 让 SQLite 查询结果可以通过列名访问。
        conn.row_factory = sqlite3.Row

        rows = conn.execute(
            """
            SELECT
                id,
                title,
                created_at,
                updated_at
            FROM conversations
            ORDER BY updated_at DESC
            """
        ).fetchall()

    return [
        dict(row)
        for row in rows
    ]


# ==============================
# 5. 保存消息
# ==============================

def add_message(
    conversation_id,
    role,
    content,
    tools=None,
):

    if tools is None:
        tools = []

    tools_json = json.dumps(
        tools,
        ensure_ascii=False,
    )

    with sqlite3.connect(DB_PATH) as conn:

        conn.execute(
            """
            INSERT INTO messages (
                conversation_id,
                role,
                content,
                tools_json
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                conversation_id,
                role,
                content,
                tools_json,
            ),
        )

        # 更新这个对话的修改时间。
        conn.execute(
            """
            UPDATE conversations
            SET updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                conversation_id,
            ),
        )

        conn.commit()


# ==============================
# 6. 读取某个对话的全部消息
# ==============================

def get_messages(
    conversation_id,
):

    with sqlite3.connect(DB_PATH) as conn:

        conn.row_factory = sqlite3.Row

        rows = conn.execute(
            """
            SELECT
                role,
                content,
                tools_json
            FROM messages
            WHERE conversation_id = ?
            ORDER BY id ASC
            """,
            (
                conversation_id,
            ),
        ).fetchall()

    messages = []

    for row in rows:

        messages.append(
            {
                "role": row["role"],

                "content": row["content"],

                "tools": json.loads(
                    row["tools_json"]
                ),
            }
        )

    return messages


# ==============================
# 7. 修改对话标题
# ==============================

def rename_conversation(
    conversation_id,
    title,
):

    with sqlite3.connect(DB_PATH) as conn:

        conn.execute(
            """
            UPDATE conversations
            SET
                title = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                title,
                conversation_id,
            ),
        )

        conn.commit()


# ==============================
# 8. 删除对话
# ==============================

def delete_conversation(
    conversation_id,
):

    with sqlite3.connect(DB_PATH) as conn:

        conn.execute(
            """
            DELETE FROM messages
            WHERE conversation_id = ?
            """,
            (
                conversation_id,
            ),
        )

        conn.execute(
            """
            DELETE FROM agent_protocol
            WHERE conversation_id = ?
            """,
            (
                conversation_id,
            ),
        )

        conn.execute(
            """
            DELETE FROM conversations
            WHERE id = ?
            """,
            (
                conversation_id,
            ),
        )

        conn.commit()



def add_agent_protocol_messages(
    conversation_id,
    messages,
):

    with sqlite3.connect(DB_PATH) as conn:

        for message in messages:

            message_json = json.dumps(
                message,
                ensure_ascii=False,
            )

            conn.execute(
                """
                INSERT INTO agent_protocol (
                    conversation_id,
                    message_json
                )
                VALUES (?, ?)
                """,
                (
                    conversation_id,
                    message_json,
                ),
            )

        conn.commit()

def get_agent_protocol_messages(
    conversation_id,
):

    with sqlite3.connect(DB_PATH) as conn:

        rows = conn.execute(
            """
            SELECT message_json
            FROM agent_protocol
            WHERE conversation_id = ?
            ORDER BY id ASC
            """,
            (
                conversation_id,
            ),
        ).fetchall()


    messages = []

    for row in rows:

        message = json.loads(
            row[0]
        )

        messages.append(
            message
        )


    return messages