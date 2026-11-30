"""Application API for per-user workspace file operations."""

from __future__ import annotations

from apps.config import EnvConfig
from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.user_workspace import fs as workspace_fs
from apps.shared.user_workspace.domain import (
    DEFAULT_LIST_MAX_FILES,
    normalize_workspace_path_prefix,
    normalize_workspace_relative_path,
)

_PATH_ERROR_CODE = "USER_WORKSPACE_INVALID_PATH"


def _resolve_relative_path(path: str) -> str:
    try:
        return normalize_workspace_relative_path(path)
    except ValueError as e:
        raise ValidationError(str(e), details={"code": _PATH_ERROR_CODE}) from e


class UserWorkspaceService:
    """Tenant/user-scoped workspace on the host data root (same tree as bash sandbox `/workspace`)."""

    def __init__(self, *, tenant_id: int, user_id: int, data_root: str) -> None:
        self.tenant_id = tenant_id
        self.user_id = user_id
        self.data_root = data_root

    @classmethod
    def for_actor(cls, *, tenant_id: int, user_id: int) -> UserWorkspaceService:
        return cls(tenant_id=tenant_id, user_id=user_id, data_root=EnvConfig.DATA_ROOT_PATH)

    def list_files(
        self,
        *,
        path_prefix: str = "",
        name_glob: str | None = None,
        max_files: int = DEFAULT_LIST_MAX_FILES,
    ) -> dict:
        try:
            normalize_workspace_path_prefix(path_prefix)
        except ValueError as e:
            raise ValidationError(str(e), details={"code": _PATH_ERROR_CODE}) from e
        return workspace_fs.list_workspace_files(
            self.data_root,
            self.tenant_id,
            self.user_id,
            path_prefix=path_prefix,
            name_glob=name_glob,
            max_files=max_files,
        )

    def grep_files(
        self,
        pattern: str,
        *,
        case_insensitive: bool = False,
        max_matches: int = 100,
    ) -> dict:
        try:
            return workspace_fs.grep_workspace_files(
                self.data_root,
                self.tenant_id,
                self.user_id,
                pattern,
                case_insensitive=case_insensitive,
                max_matches=max_matches,
            )
        except ValueError as e:
            raise ValidationError(
                str(e),
                details={"code": "USER_WORKSPACE_GREP_INVALID"},
            ) from e

    def read_file(self, path: str) -> str:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.read_workspace_file(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
        )

    def write_file(self, path: str, content: str) -> dict[str, str]:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.write_workspace_file(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            content,
        )

    def patch_file(self, path: str, old_text: str, new_text: str) -> dict[str, str]:
        relative_path = _resolve_relative_path(path)
        return workspace_fs.patch_workspace_file(
            self.data_root,
            self.tenant_id,
            self.user_id,
            relative_path,
            old_text,
            new_text,
        )