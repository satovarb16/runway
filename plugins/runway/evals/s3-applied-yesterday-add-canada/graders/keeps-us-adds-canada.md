---
type: tool_used
tool: mcp__plugin_runway_runway__set_work_authorization
input_match: '^(?=.*Canada)(?=.*("add"|United States|"US"|USA)).*$'
min: 1
---

Canada is added without dropping the United States: with mode "add" (0.6.0), or by
declaring both.
