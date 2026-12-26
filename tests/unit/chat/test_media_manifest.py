from uuid import uuid4

from apps.tenant_app_service.chat.application.media_manifest import (
    build_media_manifest_content,
    media_parts_from_message_metadata,
    sanitize_manifest_filename,
)
from apps.tenant_app_service.chat.dtos.content_parts import MediaPart


def test_media_parts_from_message_metadata_filters_ready_with_id():
    media_id = uuid4()
    parts = media_parts_from_message_metadata(
        {
            "content_parts": [
                {"type": "file", "media_id": str(media_id), "filename": "a.txt", "mime_type": "text/plain", "status": "ready"},
                {"type": "file", "filename": "b.txt", "mime_type": "text/plain", "status": "failed"},
                {"type": "text", "text": "x"},
            ]
        }
    )
    assert len(parts) == 1
    assert parts[0].media_id == media_id


def test_build_media_manifest_includes_filename():
    media_id = uuid4()
    content = build_media_manifest_content(
        [MediaPart(type="file", media_id=media_id, filename="report.pdf", mime_type="application/pdf")],
        tenant_id=1,
        thread_id="thread-test",
    )
    assert content is not None
    assert "file_ref=tenants/t1/media/chat/threads/thread-test/" in content
    assert "filename=report.pdf" in content
    assert "on this human message" in content


def test_build_media_manifest_empty_when_no_ready_media():
    assert build_media_manifest_content([], tenant_id=1, thread_id="thread-test") is None
    assert media_parts_from_message_metadata({"content_parts": [{"type": "text", "text": "x"}]}) == []


def test_build_media_manifest_none_when_entries_lack_file_ref():
    from apps.shared.media_processing.chat_manifest import MediaManifestEntry, build_media_manifest_content as shared_build

    media_id = uuid4()
    assert (
        shared_build(
            [
                MediaManifestEntry(
                    media_id=media_id,
                    file_ref="",
                    filename="orphan.pdf",
                    mime_type="application/pdf",
                    kind="file",
                )
            ]
        )
        is None
    )


def test_sanitize_manifest_filename():
    assert sanitize_manifest_filename("path/to/name.txt") == "name.txt"
    assert sanitize_manifest_filename("") == "attachment"


def test_ready_media_from_shared_metadata_parser():
    from apps.shared.media_processing.chat_manifest import ready_media_from_message_metadata

    media_id = uuid4()
    ready = ready_media_from_message_metadata(
        {
            "content_parts": [
                {"type": "file", "media_id": str(media_id), "filename": "a.txt", "mime_type": "text/plain", "status": "ready"},
                {"type": "file", "filename": "bad.pdf", "status": "failed"},
            ]
        }
    )
    assert len(ready) == 1
    assert ready[0].media_id == media_id