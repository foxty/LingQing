import pytest

from apps.shared.media_processing.html_extraction import normalize_html_for_extraction
from apps.shared.media_processing.pipeline import ProcessingPipeline


def test_normalize_html_strips_style_and_tags():
    raw = """<!DOCTYPE html><html><head><style>.x{color:red}</style>
    <title>Page title</title></head><body><h1>Visible</h1><script>ignored();</script></body></html>"""
    text = normalize_html_for_extraction(raw)
    assert "color:red" not in text
    assert "ignored" not in text
    assert "Visible" in text
    assert "Page title" in text


@pytest.mark.asyncio
async def test_pipeline_normalizes_html_for_document_mode():
    html = b"<html><head><style>" + b"x" * 5000 + b"</style></head><body><p>body text</p></body></html>"
    pipeline = ProcessingPipeline(document_parser=pytest.fail)
    artifact = await pipeline.process(
        data=html,
        filename="page.html",
        mime_type="text/html",
        mode="document",
    )
    assert artifact.text is not None
    assert "body text" in artifact.text
    assert len(artifact.text) < len(html)