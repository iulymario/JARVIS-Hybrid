import os
import shutil
import subprocess
from pathlib import Path

from jarvis_hybrid.security.gate import Action
from jarvis_hybrid.security.paths import reject_link_chain

APPS = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe", "explorer": "explorer.exe"}


def _validated_binary(candidate: Path, expected_name: str) -> Path | None:
    """Return the resolved executable only if it is an absolute, non-link file."""
    try:
        candidate = Path(candidate)
        if not candidate.is_absolute() or not candidate.is_file():
            return None
        reject_link_chain(candidate)
        resolved = candidate.resolve(strict=True)
        if not resolved.is_file() or resolved.name.lower() != expected_name.lower():
            return None
        return resolved
    except (OSError, PermissionError, RuntimeError):
        return None


def resolve_executable(app):
    windows_raw = os.environ.get("SystemRoot") or r"C:\Windows"
    windows = Path(windows_raw)
    if app in APPS:
        expected = APPS[app]
        path = _validated_binary(windows / "System32" / expected, expected)
    elif app == "project":
        expected = "explorer.exe"
        path = _validated_binary(windows / expected, expected)
    elif app == "vscode":
        expected = "Code.exe"
        candidates = []
        for env_key in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
            base = os.environ.get(env_key, "").strip()
            if base and Path(base).is_absolute():
                root = Path(base)
                if env_key == "LOCALAPPDATA":
                    candidates.append(root / "Programs" / "Microsoft VS Code" / expected)
                else:
                    candidates.append(root / "Microsoft VS Code" / expected)
        command = shutil.which("code.cmd")
        if command:
            try:
                cmd_path = Path(command)
                if cmd_path.is_absolute():
                    reject_link_chain(cmd_path)
                    candidates.append(cmd_path.resolve(strict=True).parent.parent / expected)
            except (OSError, PermissionError, RuntimeError):
                pass
        path = next((resolved for c in candidates if (resolved := _validated_binary(c, expected)) is not None), None)
    else:
        raise PermissionError("Aplicație neaprobată.")
    if path is None:
        raise FileNotFoundError(f"Executabil indisponibil: {app}")
    return path


def open_app(app, project, gate, confirm, token=None):
    if app not in {*APPS, "project", "vscode"}:
        raise PermissionError("Aplicație neaprobată.")
    if app in {"project", "vscode"}:
        if project is None:
            raise ValueError("Alege mai întâi folderul cu /project.")
        project_path = Path(project)
        reject_link_chain(project_path, "Proiectul nu poate conține linkuri simbolice sau reparse points.")
        if not project_path.resolve(strict=True).is_dir():
            raise ValueError("Proiectul trebuie să fie un director existent.")
    executable = resolve_executable(app)
    args = [str(executable)]
    if app in {"project", "vscode"}:
        args.append(str(project))
    gate.authorize(Action(f"app.{app}", subprocess.list2cmdline(args)), confirm)
    if token:
        token.check()
    subprocess.Popen(args, shell=False, cwd=str(executable.parent))
