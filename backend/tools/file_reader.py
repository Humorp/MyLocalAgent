from pathlib import Path

from backend.file_manager import (
    KNOWLEDGE_DIR,
)


ALLOWED_EXTENSIONS = {
    ".txt",
    ".md",
}


MAX_CHARACTERS = 12000


def read_file(
    relative_path: str,
) -> dict:

    try:

        target_file = (
            KNOWLEDGE_DIR
            / relative_path
        ).resolve()


        knowledge_root = (
            KNOWLEDGE_DIR.resolve()
        )


        # 防止 ../../ 等路径逃逸
        if (
            target_file != knowledge_root
            and knowledge_root
            not in target_file.parents
        ):

            return {
                "success": False,
                "error": (
                    "文件必须位于知识目录中"
                ),
            }


        if not target_file.exists():

            return {
                "success": False,
                "error": (
                    f"文件不存在："
                    f"{relative_path}"
                ),
            }


        if not target_file.is_file():

            return {
                "success": False,
                "error": "目标不是文件",
            }


        extension = (
            target_file
            .suffix
            .lower()
        )


        if extension not in ALLOWED_EXTENSIONS:

            return {
                "success": False,
                "error": (
                    "read_file 只支持 "
                    "TXT 和 Markdown"
                ),
            }


        content = target_file.read_text(
            encoding="utf-8",
            errors="replace",
        )


        was_truncated = (
            len(content)
            > MAX_CHARACTERS
        )


        content = content[
            :MAX_CHARACTERS
        ]


        return {
            "success": True,
            "file_name": (
                target_file.name
            ),
            "relative_path": (
                relative_path
            ),
            "content": content,
            "truncated": (
                was_truncated
            ),
        }


    except Exception as e:

        return {
            "success": False,
            "error": str(e),
        }