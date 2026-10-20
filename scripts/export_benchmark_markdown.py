from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", help="evaluation JSON report path")
    parser.add_argument("--output", default="docs/BENCHMARK.md")
    args = parser.parse_args()

    report_path = Path(args.report)
    data = json.loads(report_path.read_text(encoding="utf-8"))
    summary = data.get("summary", {})

    lines = [
        "# Benchmark Report",
        "",
        f"- Suite: `{data.get('suite', '')}`",
        f"- Provider: `{data.get('chat_provider', '')}`",
        f"- Model: `{data.get('chat_model', '')}`",
        f"- Pass rate: **{summary.get('pass_rate', 0)}%**",
        f"- Average score: **{summary.get('average_score', 0)}**",
        f"- Average iterations: **{summary.get('average_iterations', 0)}**",
        f"- Tool success rate: **{summary.get('tool_success_rate', 0)}%**",
        "",
        "## Cases",
        "",
        "| Case | Pass | Score | Tools | Iterations | Duration (ms) |",
        "|---|---:|---:|---|---:|---:|",
    ]

    for item in data.get("results", []):
        tools = ", ".join(str(x) for x in item.get("actual_tools", [])) or "-"
        lines.append(
            f"| {item.get('case_id','')} | {'✅' if item.get('passed') else '❌'} | "
            f"{item.get('final_score',0)} | {tools} | {item.get('iterations',0)} | "
            f"{item.get('duration_ms',0)} |"
        )

    failed = [x for x in data.get("results", []) if not x.get("passed")]
    lines += ["", "## Failure Review", ""]
    if not failed:
        lines.append("No failed cases in this report.")
    else:
        for item in failed:
            lines += [
                f"### {item.get('case_id','')}",
                "",
                f"- Score: {item.get('final_score',0)}",
                f"- Tools: {item.get('actual_tools', [])}",
                f"- Error: {item.get('error') or '-'}",
                "",
            ]

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
