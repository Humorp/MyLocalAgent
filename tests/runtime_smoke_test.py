# ========================================
# MyLocalAgent v2.1 Runtime Smoke Test
# ========================================

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.observability import (
    get_runtime_metrics,
    log_event,
    new_trace_id,
)
from backend.runtime_config import (
    CONFIG_PATH,
    get_model_settings,
    get_provider_settings,
    get_runtime_config,
    reload_runtime_config,
)


def main():
    print("=== MyLocalAgent v2.1 Runtime smoke test ===")

    print("\n[1/4] Checking runtime.json...")
    assert CONFIG_PATH.exists(), CONFIG_PATH
    config = get_runtime_config()
    assert config["app"]["version"] == "2.1"
    assert not config["_meta"]["validation_errors"]
    print("PASS: runtime config loaded")

    print("\n[2/4] Checking split provider configuration...")
    model = get_model_settings()
    llama_cpp = get_provider_settings("llama_cpp")
    ollama = get_provider_settings("ollama")
    assert model["chat_provider"] == "llama_cpp"
    assert model["embedding_provider"] == "ollama"
    assert int(llama_cpp["n_gpu_layers"]) == -1
    assert str(ollama["base_url"]).startswith("http")
    print("PASS: chat = llama_cpp, embedding = ollama")

    print("\n[3/4] Checking environment override...")
    old_value = os.environ.get("MYLOCALAGENT_AGENT_MAX_ITERATIONS")
    try:
        os.environ["MYLOCALAGENT_AGENT_MAX_ITERATIONS"] = "7"
        overridden = reload_runtime_config()
        assert overridden["agent"]["max_iterations"] == 7
        print("PASS: env override -> max_iterations = 7")
    finally:
        if old_value is None:
            os.environ.pop(
                "MYLOCALAGENT_AGENT_MAX_ITERATIONS",
                None,
            )
        else:
            os.environ[
                "MYLOCALAGENT_AGENT_MAX_ITERATIONS"
            ] = old_value
        reload_runtime_config()

    print("\n[4/4] Checking JSONL observability...")
    trace_id = new_trace_id("smoke")
    log_event(
        "runtime.smoke_test",
        component="test",
        trace_id=trace_id,
        status="ok",
        duration_ms=1.23,
        details={"purpose": "v2.1 validation"},
    )
    metrics = get_runtime_metrics()
    assert metrics["event_count"] >= 1
    assert Path(metrics["log_path"]).exists()
    print("PASS: trace =", trace_id)
    print("log =", metrics["log_path"])

    print("\n=== PASS: v2.1 Runtime config is ready ===")


if __name__ == "__main__":
    main()
