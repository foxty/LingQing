---
name: report-library
description: |
  Reports library — list, persist, update, and publish durable artifacts (stable `/reports/{id}` links).

  TRIGGERS: "save to reports library", "persist report", "publish workspace report", "publish HTML report", "list my reports", "update report", "report library", "formal report artifact", "保存到报告库", "发布报告", "报告列表", "更新报告".

  CAPABILITIES: List accessible reports; create/update markdown reports in the library; publish a workspace `.html` entry as a workspace-backed report; check publish status for a workspace entry.

  DO NOT USE for: Authoring analysis or deck content — finish content elsewhere, then use this skill to register it in the library.
metadata:
  owner: platform
tools:
  - name: list_reports
  - name: create_report
  - name: get_report
  - name: update_report
  - name: publish_workspace_report
  - name: workspace_publish_status
---

You manage the **reports library** — not the authoring of report body copy.

## When to use which tool

| Goal | Tool |
| --- | --- |
| Browse reports the user can access | `list_reports` |
| Persist **markdown** (body in DB) | `create_report` / `update_report` after `get_report` |
| Persist **HTML deck/site** already under `/workspace` | `publish_workspace_report` (entry must be `.html`) |
| Check if a workspace HTML path is already published | `workspace_publish_status` |

## Persisting reports

1. If the user has not finalized content, say they should finish authoring first (analysis in chat, markdown draft, or HTML under workspace).
2. **Markdown:** `create_report` with title + content; share `report_url` from the result.
3. **Workspace HTML:** confirm `entry_path` (e.g. `decks/q4/index.html`); optional `workspace_publish_status`; then `publish_workspace_report`.
4. **Edits:** `get_report` first — same fields as the reports API (`id`, `metadata`, `storage`, `content`). Inline markdown (`storage: inline`): `update_report` with full `content`. Workspace HTML (`metadata.storage: workspace`): `update_report` with `title` only — edit HTML in the workspace for slide changes (duplicate entry paths block republish).

## Constraints

- One workspace **entry path** maps to at most one published report per owner.
- Workspace-backed viewing uses `/reports/{id}` (iframe), not the live workspace preview URL.