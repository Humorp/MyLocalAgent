from pathlib import Path


# ========================================
# 1. 文件目录配置
# ========================================

KNOWLEDGE_DIR = Path(
    r"F:\AI\data\knowledge"
)

UPLOADS_DIR = (
    KNOWLEDGE_DIR / "uploads"
)


# 当前允许上传的文件类型
ALLOWED_EXTENSIONS = {
    ".txt",
    ".md",
    ".csv",
}


# 最大文件大小：20 MB
MAX_FILE_SIZE = (
    20 * 1024 * 1024
)


# ========================================
# 2. 清理文件名
# ========================================

def clean_filename(filename: str) -> str:

    # Path(...).name 可以去掉文件名前面的路径
    #
    # 比如：
    # abc/def/test.csv
    #
    # 最后只保留：
    # test.csv

    filename = Path(filename).name

    # 准备一个列表，
    # 用来逐个保存合法字符
    cleaned = []

    for char in filename:

        # isalnum()
        # 判断是不是字母或数字。
        #
        # 中文字符也会被视为合法字符。
        if (
            char.isalnum()
            or char in "._-"
        ):
            cleaned.append(char)

        else:

            # 非法字符替换成 _
            cleaned.append("_")

    # 把列表重新拼成字符串
    return "".join(cleaned)


# ========================================
# 3. 保存上传文件
# ========================================

def save_uploaded_file(
    uploaded_file,
    conversation_id: str,
):

    # 清理原始文件名
    filename = clean_filename(
        uploaded_file.name
    )

    # 获取文件扩展名
    extension = (
        Path(filename)
        .suffix
        .lower()
    )

    # 检查文件类型
    if extension not in ALLOWED_EXTENSIONS:

        raise ValueError(
            f"暂不支持该文件类型：{extension}"
        )


    # 从 Streamlit 获取文件二进制数据
    file_bytes = uploaded_file.getvalue()


    # 检查文件大小
    if len(file_bytes) > MAX_FILE_SIZE:

        raise ValueError(
            "文件不能超过 20 MB"
        )


    # 每个 conversation 建立自己的目录
    conversation_dir = (
        UPLOADS_DIR / conversation_id
    )

    conversation_dir.mkdir(
        parents=True,
        exist_ok=True,
    )


    # 完整文件位置
    target_path = (
        conversation_dir / filename
    )


    # 真正写入硬盘
    target_path.write_bytes(
        file_bytes
    )


    # 得到相对于 knowledge 的路径
    #
    # 例如：
    #
    # uploads/abc123/experiment.csv
    relative_path = (
        target_path
        .relative_to(KNOWLEDGE_DIR)
        .as_posix()
    )


    return {
        "name": filename,
        "relative_path": relative_path,
        "size": len(file_bytes),
        "extension": extension,
    }


# ========================================
# 4. 获取某个对话已经上传的文件
# ========================================

def list_uploaded_files(
    conversation_id: str,
):

    conversation_dir = (
        UPLOADS_DIR / conversation_id
    )


    # 如果目录还不存在，
    # 表示这个对话还没有上传文件。
    if not conversation_dir.exists():

        return []


    files = []


    # 遍历目录里的所有内容
    for path in conversation_dir.iterdir():

        # 只处理真正的文件
        if not path.is_file():
            continue


        relative_path = (
            path
            .relative_to(KNOWLEDGE_DIR)
            .as_posix()
        )


        files.append(
            {
                "name": path.name,
                "relative_path": relative_path,
                "size": path.stat().st_size,
                "modified_time": path.stat().st_mtime,
            }
        )


    # 按修改时间倒序排列：
    # 最新上传的文件排最前面
    files.sort(
        key=lambda item: item[
            "modified_time"
        ],
        reverse=True,
    )


    return files