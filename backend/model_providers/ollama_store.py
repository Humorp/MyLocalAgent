# ========================================
# MyLocalAgent v2.1
# Reuse GGUF model layer from Ollama store
# ========================================

from __future__ import annotations

import json
import os
from pathlib import Path


MODEL_MEDIA_TYPE = (
    "application/vnd.ollama.image.model"
)


def _expand_path(value: str | None) -> Path | None:
    if not value:
        return None

    value = str(value)

    if value == "${OLLAMA_MODELS}":
        value = os.getenv(
            "OLLAMA_MODELS",
            "",
        )

    if not value:
        return None

    return Path(
        os.path.expandvars(
            os.path.expanduser(value)
        )
    )


def get_ollama_model_root(
    configured: str | None = None,
) -> Path:
    candidates = [
        _expand_path(configured),
        _expand_path(
            os.getenv("OLLAMA_MODELS")
        ),
        Path.home() / ".ollama" / "models",
    ]

    for candidate in candidates:
        if (
            candidate is not None
            and candidate.exists()
        ):
            return candidate

    raise FileNotFoundError(
        "找不到 Ollama 模型目录。"
        "请设置 OLLAMA_MODELS 或 "
        "providers.llama_cpp.ollama_models_dir。"
    )


def _parse_model_name(
    model_name: str,
) -> tuple[str, str, str]:
    model_name = str(model_name).strip()

    if ":" in model_name:
        base, tag = model_name.rsplit(
            ":",
            1,
        )
    else:
        base = model_name
        tag = "latest"

    parts = [
        item
        for item in base.split("/")
        if item
    ]

    if len(parts) == 1:
        namespace = "library"
        name = parts[0]
    else:
        namespace = "/".join(
            parts[:-1]
        )
        name = parts[-1]

    return namespace, name, tag


def resolve_ollama_model_blob(
    model_name: str,
    models_dir: str | None = None,
) -> Path:
    root = get_ollama_model_root(
        models_dir
    )

    namespace, name, tag = (
        _parse_model_name(model_name)
    )

    manifest = (
        root
        / "manifests"
        / "registry.ollama.ai"
        / Path(namespace)
        / name
        / tag
    )

    if not manifest.exists():
        raise FileNotFoundError(
            "找不到 Ollama manifest："
            f"{manifest}"
        )

    data = json.loads(
        manifest.read_text(
            encoding="utf-8"
        )
    )

    layers = data.get("layers", [])

    model_layer = None

    for layer in layers:
        if layer.get(
            "mediaType"
        ) == MODEL_MEDIA_TYPE:
            model_layer = layer
            break

    if model_layer is None:
        raise RuntimeError(
            "Ollama manifest 中没有找到 GGUF model layer。"
        )

    digest = str(
        model_layer.get("digest", "")
    )

    if not digest.startswith(
        "sha256:"
    ):
        raise RuntimeError(
            "Ollama model layer digest 格式异常。"
        )

    blob_name = "sha256-" + digest.split(
        ":",
        1,
    )[1]

    blob_path = root / "blobs" / blob_name

    if not blob_path.exists():
        raise FileNotFoundError(
            f"找不到 Ollama model blob：{blob_path}"
        )

    with blob_path.open("rb") as file:
        magic = file.read(4)

    if magic != b"GGUF":
        raise RuntimeError(
            "发现的 Ollama model blob 不是 GGUF 文件。"
        )

    return blob_path
