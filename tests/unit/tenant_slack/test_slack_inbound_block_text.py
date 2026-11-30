"""Unit tests for shared Slack Block Kit → ingress text rendering."""

from apps.tenant_app_service.agent_ingress.slack.inbound_message_context import assemble_slack_inbound_message
from apps.tenant_app_service.agent_ingress.slack.slack_inbound_block_text import (
    merge_slack_plain_and_blocks,
    text_from_slack_blocks,
    text_from_slack_message_blocks,
)


def test_merge_joins_disjoint_plain_text_and_block_content():
    message = {
        "text": "Question for you",
        "blocks": [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [{"type": "text", "text": "Supporting table data below"}],
                    }
                ],
            }
        ],
    }
    merged = merge_slack_plain_and_blocks(message)
    assert merged.startswith("Question for you")
    assert "Supporting table data below" in merged
    assert "\n\n" in merged


def test_merge_prefers_richer_blocks_over_subset_plain_text():
    message = {
        "text": "Title",
        "blocks": [
            {
                "type": "rich_text",
                "elements": [
                    {
                        "type": "rich_text_section",
                        "elements": [
                            {"type": "text", "text": "Title"},
                            {"type": "text", "text": " with extra detail"},
                        ],
                    }
                ],
            }
        ],
    }
    assert merge_slack_plain_and_blocks(message) == "Title with extra detail"


def test_message_blocks_merge_nested_text_and_blocks():
    message_blocks = [
        {
            "message": {
                "text": "notify",
                "blocks": [
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": "*Full* section body"},
                    }
                ],
            }
        }
    ]
    result = text_from_slack_message_blocks(message_blocks)
    assert "*Full* section body" in result
    assert "notify" not in result or "Full" in result


def test_data_table_renders_caption_and_markdown_rows():
    blocks = [
        {
            "type": "data_table",
            "caption": "Quarterly metrics",
            "rows": [
                [
                    {"type": "raw_text", "text": "KPI"},
                    {"type": "raw_text", "text": "Value"},
                ],
                [
                    {"type": "raw_text", "text": "Revenue"},
                    {"type": "raw_number", "number": 42},
                ],
            ],
        }
    ]
    rendered = text_from_slack_blocks(blocks)
    assert "Quarterly metrics" in rendered
    assert "| KPI | Value |" in rendered
    assert "| Revenue | 42 |" in rendered


def test_message_blocks_joins_multiple_forwarded_messages():
    message_blocks = [
        {
            "message": {
                "blocks": [
                    {
                        "type": "rich_text",
                        "elements": [
                            {
                                "type": "rich_text_section",
                                "elements": [{"type": "text", "text": "first share"}],
                            }
                        ],
                    }
                ],
            }
        },
        {
            "message": {
                "blocks": [
                    {
                        "type": "rich_text",
                        "elements": [
                            {
                                "type": "rich_text_section",
                                "elements": [{"type": "text", "text": "second share"}],
                            }
                        ],
                    }
                ],
            }
        },
    ]
    result = text_from_slack_message_blocks(message_blocks)
    first_idx = result.index("first share")
    second_idx = result.index("second share")
    assert first_idx < second_idx


def test_rich_text_list_quote_preformatted_link_emoji_in_top_level_blocks():
    blocks = [
        {
            "type": "rich_text",
            "elements": [
                {
                    "type": "rich_text_list",
                    "style": "bullet",
                    "elements": [
                        {
                            "type": "rich_text_section",
                            "elements": [{"type": "text", "text": "item one"}],
                        }
                    ],
                },
                {
                    "type": "rich_text_quote",
                    "elements": [
                        {
                            "type": "rich_text_section",
                            "elements": [{"type": "text", "text": "quoted line"}],
                        }
                    ],
                },
                {
                    "type": "rich_text_preformatted",
                    "elements": [
                        {
                            "type": "rich_text_section",
                            "elements": [{"type": "text", "text": "code line"}],
                        }
                    ],
                },
                {
                    "type": "rich_text_section",
                    "elements": [
                        {"type": "emoji", "name": "wave"},
                        {"type": "link", "url": "https://example.com", "text": "docs"},
                    ],
                },
            ],
        }
    ]
    rendered = text_from_slack_blocks(blocks)
    assert "• item one" in rendered
    assert "> quoted line" in rendered
    assert "```" in rendered and "code line" in rendered
    assert ":wave:" in rendered
    assert "docs" in rendered


def test_section_fields_and_context_blocks():
    blocks = [
        {
            "type": "section",
            "fields": [
                {"type": "mrkdwn", "text": "*Priority*\nHigh"},
                {"type": "mrkdwn", "text": "*Owner*\nTeam A"},
            ],
        },
        {
            "type": "context",
            "elements": [
                {"type": "mrkdwn", "text": "Posted yesterday"},
                {"type": "mrkdwn", "text": "via workflow"},
            ],
        },
    ]
    rendered = text_from_slack_blocks(blocks)
    assert "*Priority*" in rendered
    assert "Team A" in rendered
    assert "Posted yesterday" in rendered
    assert "via workflow" in rendered


def test_forward_uses_message_blocks_table_not_shallow_attachment_text():
    event = {
        "type": "message",
        "channel": "D123",
        "user": "U123",
        "text": "explain this table",
        "ts": "1700000000.000100",
        "channel_type": "im",
        "attachments": [
            {
                "is_share": True,
                "author_id": "U_ORIG",
                "author_name": "Pat",
                "channel_id": "C_SRC",
                "ts": "1.0",
                "text": "Table (2 rows)",  # shallow preview; must not hide structured body
                "message_blocks": [
                    {
                        "message": {
                            "text": "Table (2 rows)",
                            "blocks": [
                                {
                                    "type": "table",
                                    "rows": [
                                        [
                                            {"type": "raw_text", "text": "X"},
                                            {"type": "raw_text", "text": "Y"},
                                        ]
                                    ],
                                }
                            ],
                        }
                    }
                ],
            }
        ],
    }
    assembly = assemble_slack_inbound_message(event)
    assert "| X | Y |" in assembly.content
    assert "explain this table" in assembly.content
