# ========================================
# MyLocalAgent v2.4
# Live Agent Benchmark
# ========================================

import argparse

from backend.evaluation_engine import run_evaluation_suite


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--suite", default="core")
    parser.add_argument("--judge", action="store_true")
    args = parser.parse_args()

    print("=== MyLocalAgent v2.4 live evaluation ===")
    print("suite =", args.suite)
    print("llm_judge =", args.judge)

    report = run_evaluation_suite(
        args.suite,
        use_llm_judge=args.judge,
        save=True,
    )

    print("\nSummary:")
    for key, value in report["summary"].items():
        print(f"  {key}: {value}")

    print("\nCases:")
    for item in report["results"]:
        flag = "PASS" if item["passed"] else "FAIL"
        print(
            f"  [{flag}] {item['case_id']} | "
            f"score={item['final_score']} | "
            f"tools={item['actual_tools']} | "
            f"iterations={item['iterations']} | "
            f"duration={item['duration_ms']} ms"
        )

    print("\nreport =", report.get("report_path"))
    print("=== DONE ===")


if __name__ == "__main__":
    main()
