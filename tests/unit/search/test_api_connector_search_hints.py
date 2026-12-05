from apps.shared.search.retrieval_service import SearchService
from apps.shared.search.schemas import ApiConnectorSearchResult


def test_api_connector_to_item_includes_flat_connector_fields_and_hints():
    svc = SearchService.__new__(SearchService)
    result = ApiConnectorSearchResult(
        operation_uid="conn-op-1",
        connector_id=7,
        connector_name="Test Connector",
        connector_description="Desc",
        connector_base_url="https://api.example.com",
        connector_credential_mode="oauth",
        connector_has_agent_instructions=True,
        method="GET",
        path_template="/v1/items",
        operation_id=42,
        summary="List items",
    )
    item = svc._api_connector_to_item(result)
    content = item.contents[0]
    assert content["operation_id"] == 42
    assert content["connector_id"] == 7
    assert content["connector_name"] == "Test Connector"
    assert content["connector_base_url"] == "https://api.example.com"
    assert content["connector_has_agent_instructions"] is True
    assert "connector" not in content or not isinstance(content.get("connector"), dict)
    assert len(content["hints"]) == 2