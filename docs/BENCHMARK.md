# Benchmark Report

- Suite: `graduation_all`
- Provider: `ollama`
- Model: `qwen38-agent:latest`
- Pass rate: **100.0%**
- Average score: **100.0**
- Average iterations: **1.93**
- Tool success rate: **100.0%**

## Cases

| Case | Pass | Score | Tools | Iterations | Duration (ms) |
|---|---:|---:|---|---:|---:|
| calculator_exact | ✅ | 100.0 | calculator | 2 | 4687.28 |
| calculator_subtraction | ✅ | 100.0 | calculator | 2 | 1941.98 |
| calculator_parentheses | ✅ | 100.0 | calculator | 2 | 1941.12 |
| calculator_division | ✅ | 100.0 | calculator | 2 | 1314.76 |
| parallel_calculators | ✅ | 100.0 | calculator, calculator | 2 | 3540.32 |
| parallel_three_calculators | ✅ | 100.0 | calculator, calculator, calculator | 2 | 4256.35 |
| no_tool_control | ✅ | 100.0 | - | 1 | 558.62 |
| no_tool_roles_control | ✅ | 100.0 | - | 1 | 591.29 |
| rag_unique_codename | ✅ | 100.0 | search_knowledge_base | 2 | 311750.1 |
| rag_unique_numbers | ✅ | 100.0 | search_knowledge_base | 2 | 305876.37 |
| web_fetch_example | ✅ | 100.0 | fetch_web_page | 2 | 2667.6 |
| web_search_and_fetch | ✅ | 100.0 | web_search, fetch_web_page | 3 | 15034.08 |
| mcp_demo_sha256 | ✅ | 100.0 | mcp_demo__sha256_text | 2 | 3466.95 |
| mcp_filesystem_allowed_dirs | ✅ | 100.0 | mcp_filesystem__list_allowed_directories | 2 | 2333.58 |

## Failure Review

No failed cases in this report.
