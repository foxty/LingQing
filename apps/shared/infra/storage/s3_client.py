"""Shared boto3 S3 client construction."""

from __future__ import annotations

from typing import Any


def create_s3_client(
    *,
    region: str,
    endpoint_url: str | None = None,
    access_key_id: str | None = None,
    secret_access_key: str | None = None,
    use_ssl: bool = True,
) -> Any:
    try:
        import boto3
    except ImportError as exc:
        raise ImportError("boto3 is required for S3 storage. Install with: pip install boto3") from exc

    client_kwargs: dict[str, Any] = {
        "region_name": region,
        "use_ssl": use_ssl,
    }
    if endpoint_url:
        client_kwargs["endpoint_url"] = endpoint_url
    if access_key_id and secret_access_key:
        client_kwargs["aws_access_key_id"] = access_key_id
        client_kwargs["aws_secret_access_key"] = secret_access_key
    return boto3.client("s3", **client_kwargs)
