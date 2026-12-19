"""HTTP query coercion for connector execution."""

from apps.shared.external_systems.api_connector.execution import ApiConnectorExecutionService


def test_coerce_http_query_params_converts_bools_to_strings():
    coerced = ApiConnectorExecutionService._coerce_http_query_params(
        {"includeItemsFromAllDrives": True, "supportsAllDrives": False, "pageSize": 10},
    )
    assert coerced == {
        "includeItemsFromAllDrives": "true",
        "supportsAllDrives": "false",
        "pageSize": 10,
    }


def test_coerce_http_query_params_skips_none():
    assert ApiConnectorExecutionService._coerce_http_query_params({"q": "mimeType='text/plain'", "x": None}) == {
        "q": "mimeType='text/plain'",
    }