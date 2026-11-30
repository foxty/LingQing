"""Slack Block Kit → agent-visible plain text (ingress: events and forwarded messages)."""

from __future__ import annotations

from typing import Any, Mapping


def merge_slack_plain_and_blocks(payload: Mapping[str, Any]) -> str:
    """Combine Slack ``text`` with structured ``blocks`` on a message or attachment."""
    plain = (payload.get("text") or "").strip()
    blocks = payload.get("blocks")
    block_text = text_from_slack_blocks(blocks) if isinstance(blocks, list) else ""
    if not block_text:
        return plain
    if not plain:
        return block_text
    if plain == block_text:
        return plain
    if plain in block_text and len(block_text) > len(plain):
        return block_text
    if block_text in plain:
        return plain
    return f"{plain}\n\n{block_text}"


def text_from_slack_message_blocks(message_blocks: Any) -> str:
    """Flatten ``message_blocks`` entries from forwarded-message attachments."""
    if not isinstance(message_blocks, list):
        return ""
    parts: list[str] = []
    for entry in message_blocks:
        if not isinstance(entry, dict):
            continue
        message = entry.get("message")
        if not isinstance(message, dict):
            continue
        extracted = merge_slack_plain_and_blocks(message)
        if extracted:
            parts.append(extracted)
    return "\n".join(parts).strip()


def text_from_slack_blocks(blocks: list[Any]) -> str:
    """Render Block Kit blocks as newline-separated plain / markdown text."""
    lines: list[str] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "rich_text":
            line = _rich_text_elements(block.get("elements"))
            if line:
                lines.append(line)
        elif block_type in {"table", "data_table"}:
            table = _slack_table_rows_to_markdown(block.get("rows"))
            if table:
                if block_type == "data_table":
                    caption = (block.get("caption") or "").strip()
                    if caption:
                        lines.append(caption)
                lines.append(table)
        elif block_type == "section":
            text_obj = block.get("text")
            if isinstance(text_obj, dict):
                text = text_obj.get("text")
                if isinstance(text, str) and text.strip():
                    lines.append(text.strip())
            field_lines = _section_field_lines(block.get("fields"))
            if field_lines:
                lines.append(field_lines)
        elif block_type == "header":
            text_obj = block.get("text")
            if isinstance(text_obj, dict):
                text = text_obj.get("text")
                if isinstance(text, str) and text.strip():
                    lines.append(text.strip())
        elif block_type == "context":
            context_line = _context_block_text(block.get("elements"))
            if context_line:
                lines.append(context_line)
        elif block_type == "divider":
            lines.append("---")
    return "\n".join(lines).strip()


def _section_field_lines(fields: Any) -> str:
    if not isinstance(fields, list):
        return ""
    lines: list[str] = []
    for field in fields:
        if not isinstance(field, dict):
            continue
        text = field.get("text")
        if isinstance(text, str) and text.strip():
            lines.append(text.strip())
    return "\n".join(lines).strip()


def _context_block_text(elements: Any) -> str:
    if not isinstance(elements, list):
        return ""
    parts: list[str] = []
    for element in elements:
        if not isinstance(element, dict):
            continue
        text = element.get("text")
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return " · ".join(parts)


def _slack_table_rows_to_markdown(rows: Any) -> str:
    if not isinstance(rows, list) or not rows:
        return ""
    parsed_rows: list[list[str]] = []
    for row in rows:
        if not isinstance(row, list):
            continue
        parsed_rows.append([_slack_table_cell_to_text(cell) for cell in row])
    if not parsed_rows:
        return ""
    return _markdown_table(parsed_rows)


def _slack_table_cell_to_text(cell: Any) -> str:
    if not isinstance(cell, dict):
        return ""
    cell_type = cell.get("type")
    if cell_type == "raw_text":
        return (cell.get("text") or "").strip()
    if cell_type == "raw_number":
        number = cell.get("number")
        if number is None:
            number = cell.get("text")
        return "" if number is None else str(number).strip()
    if cell_type == "rich_text":
        return _rich_text_elements(cell.get("elements"))
    return ""


def _markdown_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]

    def _escape(cell: str) -> str:
        return cell.replace("|", "\\|").replace("\n", " ").strip()

    lines: list[str] = []
    for index, row in enumerate(normalized):
        lines.append("| " + " | ".join(_escape(cell) for cell in row) + " |")
        if index == 0 and len(normalized) > 1:
            lines.append("| " + " | ".join("---" for _ in row) + " |")
    return "\n".join(lines)


def _rich_text_elements(elements: Any) -> str:
    if not isinstance(elements, list):
        return ""
    parts: list[str] = []
    for element in elements:
        if not isinstance(element, dict):
            continue
        element_type = element.get("type")
        if element_type == "rich_text_section":
            section_text = _rich_text_section_inline_text(element)
            if section_text:
                parts.append(section_text)
        elif element_type == "rich_text_list":
            for sub in element.get("elements") or []:
                line = _rich_text_elements([sub])
                if line:
                    parts.append(f"• {line}")
        elif element_type == "rich_text_quote":
            quote = _rich_text_elements(element.get("elements"))
            if quote:
                parts.append(f"> {quote}")
        elif element_type == "rich_text_preformatted":
            pre = _rich_text_elements(element.get("elements"))
            if pre:
                parts.append(f"```\n{pre}\n```")
    return "\n".join(part for part in parts if part).strip()


def _rich_text_section_inline_text(section: dict[str, Any]) -> str:
    chunks: list[str] = []
    for item in section.get("elements") or []:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "text":
            text = item.get("text")
            if isinstance(text, str) and text:
                chunks.append(text)
        elif item_type == "link":
            label = item.get("text") or item.get("url") or ""
            if isinstance(label, str) and label:
                chunks.append(label)
        elif item_type == "emoji":
            name = item.get("name")
            if isinstance(name, str) and name:
                chunks.append(f":{name}:")
        elif item_type == "user":
            user_id = item.get("user_id")
            if user_id:
                chunks.append(f"<@{user_id}>")
        elif item_type == "channel":
            channel_id = item.get("channel_id")
            if channel_id:
                chunks.append(f"<#{channel_id}>")
    return "".join(chunks).strip()
