"""Storage abstraction layer for file storage.

This module provides a pluggable storage interface that supports:
- Local file system
- S3-compatible cloud storage (AWS S3, Aliyun OSS, Tencent COS, MinIO, etc.)
- File adapter for RAGManager integration
"""

from .base import FileStorage
from .factory import get_object_store, reset_object_store_cache
from .file_adapter import FileAdapter, prepare_files_for_rag
from .file_storage import LocalFileStorage, S3FileStorage
from .local_object_store import LocalObjectStore
from .object_store import ListResult, ObjectMeta, ObjectStore
from .object_store_file_storage import ObjectStoreFileStorage
from .s3_object_store import S3ObjectStore

__all__ = [
    "FileStorage",
    "LocalFileStorage",
    "ObjectStoreFileStorage",
    "S3FileStorage",
    "FileAdapter",
    "prepare_files_for_rag",
    "ObjectStore",
    "ObjectMeta",
    "ListResult",
    "LocalObjectStore",
    "S3ObjectStore",
    "get_object_store",
    "reset_object_store_cache",
]
