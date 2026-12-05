"""Skill ZIP validation logic.

Validates uploaded skill ZIP files against business rules:
- Size limits
- Required SKILL.md file
- Valid YAML frontmatter (name, description)
- Skill name format constraints

Lives in the service layer because it enforces business rules for
skill uploads, not data access.
"""

from __future__ import annotations

import os
import re
import tempfile
import zipfile
from typing import BinaryIO

import yaml

from apps.shared.common.exceptions import ValidationError
from apps.shared.infra.logging import get_logger

logger = get_logger(__name__)

SKILL_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{0,62}[a-z0-9])?$")
MAX_SKILL_SIZE_BYTES = 10 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100
MAX_FILES = 1000
# Every ZIP member (file or directory) counts toward this cap so directory-only bombs
# cannot bypass MAX_FILES and block the worker during extractall.
MAX_ENTRIES = MAX_FILES * 2
# extractall creates every intermediate directory along each member path.
MAX_PATH_DEPTH = 12
MAX_DIRECTORY_ENTRIES = MAX_ENTRIES * 2
COMPRESSION_RATIO_CHECK_MIN_BYTES = 1024 * 1024


class SkillZipValidator:
    """Validates uploaded skill ZIP files.

    Enforces business rules for skill uploads (size, structure, naming).
    """

    def check_decompression_limits(self, zf: zipfile.ZipFile) -> None:
        """Reject ZIP bombs before extracting member contents to disk."""
        total_uncompressed = 0
        entry_count = 0
        file_count = 0
        directory_count = 0
        for info in zf.infolist():
            entry_count += 1
            if entry_count > MAX_ENTRIES:
                raise ValidationError(
                    f"ZIP archive exceeds maximum entry count ({MAX_ENTRIES} entries)"
                )
            parts = [p for p in info.filename.replace("\\", "/").split("/") if p and p != "."]
            if len(parts) > MAX_PATH_DEPTH:
                raise ValidationError(
                    f"ZIP member '{info.filename}' exceeds maximum path depth ({MAX_PATH_DEPTH})"
                )
            directory_count += len(parts) if info.is_dir() else max(0, len(parts) - 1)
            if directory_count > MAX_DIRECTORY_ENTRIES:
                raise ValidationError(
                    f"ZIP archive exceeds maximum directory count ({MAX_DIRECTORY_ENTRIES})"
                )
            if info.is_dir():
                continue
            file_count += 1
            if file_count > MAX_FILES:
                raise ValidationError(
                    f"ZIP archive exceeds maximum file count ({MAX_FILES} files)"
                )
            uncompressed = info.file_size
            if uncompressed < 0:
                raise ValidationError("ZIP archive contains invalid member size metadata")
            total_uncompressed += uncompressed
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValidationError(
                    f"ZIP uncompressed size exceeds {MAX_UNCOMPRESSED_BYTES // (1024 * 1024)}MB limit"
                )
            compress_size = info.compress_size
            if (
                uncompressed > COMPRESSION_RATIO_CHECK_MIN_BYTES
                and compress_size > 0
                and uncompressed / compress_size > MAX_COMPRESSION_RATIO
            ):
                raise ValidationError(
                    f"ZIP member '{info.filename}' exceeds maximum compression ratio ({MAX_COMPRESSION_RATIO}:1)"
                )

    def validate_zip(self, zip_file: BinaryIO, expected_name: str | None = None) -> dict:
        zip_file.seek(0)
        raw = zip_file.read()
        if len(raw) > MAX_SKILL_SIZE_BYTES:
            raise ValidationError(f"ZIP size exceeds 10MB limit ({len(raw)} bytes)")

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                zip_path = os.path.join(tmpdir, "upload.zip")
                with open(zip_path, "wb") as f:
                    f.write(raw)

                with zipfile.ZipFile(zip_path, "r") as zf:
                    members = zf.namelist()
                    skill_md_path = self._find_skill_md(members)
                    if not skill_md_path:
                        raise ValidationError("ZIP must contain a SKILL.md file")

                    self.check_decompression_limits(zf)
                    zf.extractall(tmpdir)

                skill_dir = os.path.dirname(os.path.join(tmpdir, skill_md_path))
                skill_md_full = os.path.join(tmpdir, skill_md_path)
                frontmatter = self._validate_skill_md(skill_md_full)

                name = frontmatter.get("name", "")
                if not name:
                    raise ValidationError("SKILL.md frontmatter must define 'name'")

                if expected_name and name != expected_name:
                    raise ValidationError(
                        f"Skill name in SKILL.md ('{name}') does not match expected name ('{expected_name}')"
                    )

                description = frontmatter.get("description", "")
                if not description:
                    raise ValidationError("SKILL.md frontmatter must define 'description'")

                has_requirements = "requirements.txt" in [os.path.basename(m) for m in members]

                return {
                    "name": name,
                    "description": description,
                    "has_requirements": has_requirements,
                    "extract_dir": skill_dir,
                }
        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError(f"Failed to process ZIP file: {e}") from e

    def _find_skill_md(self, members: list[str]) -> str | None:
        for member in members:
            if member.endswith("SKILL.md") and not member.startswith("__") and not member.startswith("."):
                return member
        return None

    def _validate_skill_md(self, path: str) -> dict:
        with open(path, encoding="utf-8") as f:
            content = f.read()

        lines = content.splitlines()
        start = 0
        while start < len(lines) and not lines[start].strip():
            start += 1

        if start >= len(lines) or lines[start].strip() != "---":
            raise ValidationError("SKILL.md must start with YAML frontmatter '---'")

        end = None
        for i in range(start + 1, len(lines)):
            if lines[i].strip() == "---":
                end = i
                break

        if end is None:
            raise ValidationError("SKILL.md has unclosed YAML frontmatter")

        frontmatter_text = "\n".join(lines[start + 1 : end])
        try:
            frontmatter = yaml.safe_load(frontmatter_text) if frontmatter_text.strip() else {}
        except yaml.YAMLError as e:
            raise ValidationError(f"Invalid YAML frontmatter: {e}") from e

        if not isinstance(frontmatter, dict):
            raise ValidationError("Frontmatter must be a YAML object")

        name = frontmatter.get("name", "")
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("Frontmatter must define non-empty 'name'")
        name = name.strip()
        if not SKILL_NAME_RE.match(name) or "--" in name:
            raise ValidationError(
                "Skill name must contain only lowercase letters, digits, hyphens, and underscores"
            )

        description = frontmatter.get("description", "")
        if not isinstance(description, str) or not description.strip():
            raise ValidationError("Frontmatter must define non-empty 'description'")

        return frontmatter

    def validate_skill_name(self, name: str) -> str:
        name = name.strip().lower()
        if not name:
            raise ValidationError("Skill name must not be empty")
        if len(name) > 64:
            raise ValidationError("Skill name must be <= 64 characters")
        if "--" in name or not SKILL_NAME_RE.match(name):
            raise ValidationError(
                "Skill name must contain only lowercase letters, digits, hyphens, and underscores"
            )
        return name
