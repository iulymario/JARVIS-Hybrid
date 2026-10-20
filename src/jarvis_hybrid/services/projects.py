import os
import time
from pathlib import Path


def scan_project(path, token=None):
    root = Path(path).resolve(strict=True)
    excluded = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".idea"}
    extensions = {}
    files = 0
    truncated = False
    deadline = time.monotonic() + 5

    def safe(p):
        if token:
            token.check()
        return not p.is_symlink() and not p.is_junction() and p.resolve().is_relative_to(root)

    for folder, dirs, names in os.walk(root, followlinks=False):
        if token:
            token.check()
        dirs[:] = [d for d in dirs if d.lower() not in excluded and safe(Path(folder) / d)]
        for name in names:
            if time.monotonic() >= deadline or files >= 3000:
                truncated = True
                break
            f = Path(folder) / name
            if not safe(f) or name.lower().startswith(".env") or name.lower().endswith((".key", ".pem", ".p12", ".pfx")):
                continue
            files += 1
            ext = f.suffix.lower() or "[fără extensie]"
            extensions[ext] = extensions.get(ext, 0) + 1
        if truncated or time.monotonic() >= deadline:
            truncated = True
            break
    top = ", ".join(f"{key}: {value}" for key, value in sorted(extensions.items(), key=lambda x: -x[1])[:12])
    return f"Proiect: {root.name}\nFișiere numărate: {files}" + (" (limită atinsă)" if truncated else "") + f"\nTipuri: {top or 'niciunul'}"
