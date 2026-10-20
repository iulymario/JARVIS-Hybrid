import os
import shutil
import subprocess
from pathlib import Path

from jarvis_hybrid.security.gate import Action

APPS = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe", "explorer": "explorer.exe"}


def resolve_executable(app):
    windows = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    if app in APPS:
        path = windows / "System32" / APPS[app]
    elif app == "project":
        path = windows / "explorer.exe"
    elif app == "vscode":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Microsoft VS Code/Code.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft VS Code/Code.exe",
        ]
        command = shutil.which("code.cmd")
        if command:
            candidates.append(Path(command).resolve().parent.parent / "Code.exe")
        path = next((p for p in candidates if p.is_file()), None)
    else:
        raise PermissionError("Aplicație neaprobată.")
    if path is None or not path.is_file():
        raise FileNotFoundError(f"Executabil indisponibil: {app}")
    return path.resolve()


def open_app(app, project, gate, confirm, token=None):
    if app not in {*APPS, "project", "vscode"}:
        raise PermissionError("Aplicație neaprobată.")
    if app in {"project", "vscode"} and project is None:
        raise ValueError("Alege mai întâi folderul cu /project.")
    executable = resolve_executable(app)
    args = [str(executable)]
    if app in {"project", "vscode"}:
        args.append(str(project))
    gate.authorize(Action(f"app.{app}", subprocess.list2cmdline(args)), confirm)
    if token:
        token.check()
    subprocess.Popen(args, shell=False, cwd=str(executable.parent))
