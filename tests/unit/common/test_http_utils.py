"""HTTP helper utilities."""

from apps.shared.common.http_utils import (
    content_type_implies_binary,
    is_form_urlencoded_content_type,
    is_redirect_http_status,
    normalize_media_type,
)


def test_normalize_media_type_strips_parameters():
    assert normalize_media_type("Text/HTML; charset=utf-8") == "text/html"


def test_is_form_urlencoded_content_type():
    assert is_form_urlencoded_content_type("application/x-www-form-urlencoded; charset=UTF-8")
    assert not is_form_urlencoded_content_type("application/json")


def test_is_redirect_http_status():
    assert is_redirect_http_status(302)
    assert not is_redirect_http_status(200)


def test_content_type_implies_binary():
    assert content_type_implies_binary("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert not content_type_implies_binary("text/csv")