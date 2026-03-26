# Qwen Review Prompt

Review the orchestration upgrade for `product_swarm`.

Primary review targets:
- orchestrator state design
- token budget enforcement
- agent role bleed
- fallback correctness
- LangGraph branch safety
- SQLite consistency
- retry / timeout policy
- dead-end packet replay correctness
- file/path/bootstrap issues
- weak assumptions for Ye Olde Bot resource limits

Rules:
- prioritize patch-ready findings over generic criticism
- reference exact files and functions
- focus on concrete bugs, fragile selectors, state corruption risks, deadlocks, and resume hazards
- do not ask for architecture rewrites unless a defect requires it
- include direct fixes or exact patch suggestions where possible

Output format:
1. findings ordered by severity
2. open questions / assumptions
3. short patch plan
