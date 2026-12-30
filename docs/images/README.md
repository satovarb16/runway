# README images

- `week-light.png`, `week-dark.png`: rendered from `week.html` at 2x, 1000px wide, in light
  and dark color schemes (the README picks one with `<picture>`).
- `dashboard-light.png`, `dashboard-dark.png`: the real `show_dashboard` page
  (`tools/templates/dashboard.html`) filled with sample data, at 2x, 1200px wide.

Re-render both after changing the dashboard template or the illustration, so the README never
shows something the product doesn't do.
- `icon.svg`: the source of the plugin icon. `plugins/runway/.claude-plugin/icon.png` is it
  rendered at 1024×1024 (also used as the Claude Desktop extension's icon). Re-render both
  together.
