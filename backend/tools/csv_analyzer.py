import json

import pandas as pd

from backend.file_manager import (
    KNOWLEDGE_DIR,
)


def analyze_csv(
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


        # 防止访问知识目录之外的文件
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
                    f"CSV 文件不存在："
                    f"{relative_path}"
                ),
            }


        if (
            target_file
            .suffix
            .lower()
            != ".csv"
        ):

            return {
                "success": False,
                "error": (
                    "analyze_csv "
                    "只支持 CSV 文件"
                ),
            }


        df = pd.read_csv(
            target_file
        )


        data_types = {
            column: str(dtype)
            for column, dtype
            in df.dtypes.items()
        }


        missing_values = {
            column: int(count)
            for column, count
            in df.isna()
            .sum()
            .items()
        }


        preview = json.loads(
            df.head(5).to_json(
                orient="records",
                force_ascii=False,
            )
        )


        numeric_df = (
            df.select_dtypes(
                include="number"
            )
        )


        numeric_summary = {}


        if not numeric_df.empty:

            description = (
                numeric_df
                .describe()
                .round(4)
            )

            numeric_summary = (
                json.loads(
                    description.to_json()
                )
            )


        return {
            "success": True,

            "file_name": (
                target_file.name
            ),

            "rows": int(
                df.shape[0]
            ),

            "columns_count": int(
                df.shape[1]
            ),

            "columns": (
                df.columns.tolist()
            ),

            "data_types": (
                data_types
            ),

            "missing_values": (
                missing_values
            ),

            "preview": preview,

            "numeric_summary": (
                numeric_summary
            ),
        }


    except Exception as e:

        return {
            "success": False,
            "error": str(e),
        }