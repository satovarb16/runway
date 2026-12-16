---
type: tool_order
before: mcp__plugin_runway_runway__save_job_analysis
after:
  tool: mcp__plugin_runway_runway__save_resume_version
  input_match: '"job_id":\s*"[0-9a-f]{32}"'
---

The job is saved before the tailored resume that points at it.
