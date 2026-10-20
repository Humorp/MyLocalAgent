# ========================================
# MyLocalAgent v2.1 Provider Factory Test
# ========================================

from backend.model_providers import (
    get_chat_provider,
    get_embedding_provider,
    reset_provider_cache,
)


def main():
    print("=== MyLocalAgent v2.1 Provider factory test ===")

    reset_provider_cache()

    chat = get_chat_provider()
    embedding = get_embedding_provider()

    assert chat.provider_name == "llama_cpp"
    assert embedding.provider_name == "ollama"

    print("PASS: chat provider =", chat.provider_name)
    print("PASS: embedding provider =", embedding.provider_name)
    print("GGUF =", chat.describe().get("model_path"))
    print("=== PASS ===")


if __name__ == "__main__":
    main()
