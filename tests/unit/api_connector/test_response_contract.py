"""Operation response contract parsing."""

from apps.shared.external_systems.api_connector.response_body import parse_operation_response_contract


def test_binary_format_declares_binary_body():
    contract = parse_operation_response_contract(
        {"type": "string", "format": "binary"},
    )
    assert contract.body_mode == "binary"
    assert contract.expects_binary_body()


def test_openapi_content_mime_and_format():
    contract = parse_operation_response_contract(
        {
            "content": {
                "text/csv": {"schema": {"type": "string"}},
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
                    "schema": {"type": "string", "format": "binary"},
                },
            },
        },
    )
    assert contract.body_mode == "auto"


def test_content_map_binary_only():
    contract = parse_operation_response_contract(
        {
            "content": {
                "application/pdf": {"schema": {"type": "string", "format": "binary"}},
            },
        },
    )
    assert contract.body_mode == "binary"