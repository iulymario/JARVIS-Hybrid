"""Shared Windows path checks. Application policy only, NOT an OS sandbox.

A path is treated as a link when it is a symlink, a junction, or carries
FILE_ATTRIBUTE_REPARSE_POINT (mount points, AppExecLinks, cloud placeholders…).
Checks use lstat() and never follow the final component. They narrow, but do not
eliminate, check-to-use races (TOCTOU).
"""
import os
import stat
from pathlib import Path

REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def is_link_like(path) -> bool:
    """True for symlinks, junctions and any Windows reparse point. Raises OSError."""
    path = Path(path)
    info = path.lstat()
    return (stat.S_ISLNK(info.st_mode) or path.is_junction()
            or bool(getattr(info, "st_file_attributes", 0) & REPARSE_POINT))


def reject_link_chain(path, message="Linkurile simbolice/reparse points nu sunt permise."):
    """Reject the path and every parent if any is link-like. Fails closed on OSError."""
    path = Path(os.path.abspath(path))
    for item in (path, *path.parents):
        try:
            if is_link_like(item):
                raise PermissionError(message)
        except PermissionError:
            raise
        except OSError as exc:
            raise PermissionError(f"Cale inaccesibilă pentru verificare: {type(exc).__name__}") from None
    return path


def is_within(path, root) -> bool:
    """Containment by path components after resolution, never by string prefix."""
    try:
        return Path(path).resolve(strict=True).is_relative_to(Path(root).resolve(strict=True))
    except (OSError, RuntimeError):
        return False

