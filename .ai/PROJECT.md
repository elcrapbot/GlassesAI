# Project

- Name: `GlassesAI`
- Purpose: bridge HeyCyan-style glasses media capture into a scanner backend
- Main code:
  - `scanner-api/`
  - `bridge/llm_bridge/`
- Working seam:
  - bridge downloads media
  - bridge calls `POST /scan-handoff`
  - scanner returns structured decisions
