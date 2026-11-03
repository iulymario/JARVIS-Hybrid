import os
import time
from pathlib import Path

from jarvis_hybrid.security.paths import is_link_like

EXCLUDED = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".idea"}
SECRET_SUFFIXES = (".key", ".pem", ".p12", ".pfx")
MAX_FILES = 3000
DEADLINE_SECONDS = 5


def scan_project(path, token=None, max_files=MAX_FILES, deadline_seconds=DEADLINE_SECONDS):
    """Count files by extension. Never follows links and never reads file contents.

    Unreadable entries, broken links and reparse points are skipped and counted
    separately instead of aborting the whole scan. The root itself must not be a
    link-like path.
    """
    if is_link_like(Path(path)):
        raise PermissionError("Rădăcina proiectului este un link/reparse point.")
    root = Path(path).resolve(strict=True)
    extensions = {}
    files = skipped = 0
    truncated = False
    deadline = time.monotonic() + deadline_seconds

    def check():
        if token:
            token.check()

    def safe(p):
        check()
        try:
            return not is_link_like(p) and p.resolve(strict=True).is_relative_to(root)
        except (OSError, RuntimeError):
            return False

    def walk_error(_error):
        nonlocal skipped
        skipped += 1

    for folder, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        check()
        kept = []
        for d in dirs:
            if d.lower() in EXCLUDED:
                continue
            if safe(Path(folder) / d):
                kept.append(d)
            else:
                skipped += 1
        dirs[:] = kept
        for name in names:
            if time.monotonic() >= deadline or files >= max_files:
                truncated = True
                break
            lowered = name.lower()
            if lowered.startswith(".env") or lowered.endswith(SECRET_SUFFIXES):
                continue
            f = Path(folder) / name
            if not safe(f):
                skipped += 1
                continue
            files += 1
            ext = f.suffix.lower() or "[fără extensie]"
            extensions[ext] = extensions.get(ext, 0) + 1
        if truncated or time.monotonic() >= deadline:
            truncated = True
            break
    top = ", ".join(f"{key}: {value}" for key, value in sorted(extensions.items(), key=lambda x: -x[1])[:12])
    report = (f"Proiect: {root.name}\nFișiere numărate: {files}" + (" (limită atinsă)" if truncated else "")
              + f"\nTipuri: {top or 'niciunul'}")
    if skipped:
        report += f"\nIntrări omise (link, reparse point sau inaccesibile): {skipped}"
    return report
