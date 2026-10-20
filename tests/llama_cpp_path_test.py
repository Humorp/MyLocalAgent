from backend.runtime_config import get_runtime_config
from backend.model_providers.ollama_store import (
    resolve_ollama_model_blob,
)


def main():
    config = get_runtime_config()
    settings = config["providers"]["llama_cpp"]

    path = resolve_ollama_model_blob(
        model_name=settings.get(
            "ollama_model",
            config["model"]["chat_model"],
        ),
        models_dir=settings.get(
            "ollama_models_dir"
        ),
    )

    print("=== MyLocalAgent v2.1 GGUF path test ===")
    print("PASS: GGUF model layer found")
    print("path =", path)
    print(
        "size =",
        round(path.stat().st_size / (1024 ** 3), 2),
        "GB",
    )


if __name__ == "__main__":
    main()
