from backend.model_providers import (
    get_chat_provider,
    reset_provider_cache,
)
from backend.runtime_config import (
    get_runtime_config,
)


def main():
    print("=== MyLocalAgent v2.1 llama.cpp smoke test ===")

    config = get_runtime_config()
    assert config["model"]["chat_provider"] == "llama_cpp"
    print("[1/4] PASS: chat_provider = llama_cpp")

    reset_provider_cache()
    provider = get_chat_provider()
    print("[2/4] Provider:", provider.describe())

    health = provider.health()
    assert health["ok"]
    print("[3/4] PASS: GGUF path is ready")

    print("[4/4] Loading model and running one short chat...")
    message = provider.chat(
        messages=[
            {
                "role": "user",
                "content": "只回答：llama.cpp直连成功",
            }
        ],
        tools=None,
        thinking=False,
    )

    print("assistant =", message.get("content", "")[:300])
    print("=== PASS: v2.1 direct llama.cpp provider is working ===")


if __name__ == "__main__":
    main()
