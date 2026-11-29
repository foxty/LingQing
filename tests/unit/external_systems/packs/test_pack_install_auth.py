"""Unit tests for pack install auth resolution."""

import pytest

from apps.shared.common.exceptions import ValidationError
from apps.shared.external_systems.api_connector.schemas import InstallPackAuthInput
from apps.shared.external_systems.packs.loader import ApiConnectorPackCatalog
from apps.shared.external_systems.packs.pack_install_auth import (
    build_auth_config_for_pack_install,
    resolve_pack_install_base_url,
)


def test_build_bearer_auth_from_grafana_pack():
    manifest = ApiConnectorPackCatalog().get("grafana")
    config = build_auth_config_for_pack_install(
        manifest,
        InstallPackAuthInput(token="glsa_example", base_url="https://grafana.test/api"),
    )
    assert config.auth_method == "bearer"
    assert config.token == "glsa_example"


def test_grafana_pack_requires_base_url_when_overridable():
    manifest = ApiConnectorPackCatalog().get("grafana")
    with pytest.raises(ValidationError, match="base_url is required"):
        resolve_pack_install_base_url(manifest, InstallPackAuthInput(token="glsa_example"))


def test_build_api_key_auth_from_newrelic_pack():
    manifest = ApiConnectorPackCatalog().get("newrelic")
    config = build_auth_config_for_pack_install(
        manifest,
        InstallPackAuthInput(api_key="NRAK-synthetic", base_url="https://api.eu.newrelic.com"),
    )
    assert config.auth_method == "api_key"
    assert config.key_name == "Api-Key"
    assert config.api_key == "NRAK-synthetic"