import os
from pathlib import Path
import subprocess
import sys


def test_imports_without_side_effects(tmp_path):
    source = Path(__file__).resolve().parents[1] / "src"
    script = """
import pkgutil, importlib, sqlite3, subprocess
def forbidden(*args, **kwargs):
    raise AssertionError("Unexpected side effect during import")
sqlite3.connect = forbidden
subprocess.Popen = forbidden
import jarvis_hybrid
for item in pkgutil.walk_packages(jarvis_hybrid.__path__, jarvis_hybrid.__name__ + "."):
    importlib.import_module(item.name)
"""
    env = dict(os.environ, PYTHONPATH=str(source), PYTHONDONTWRITEBYTECODE="1")
    result = subprocess.run([sys.executable, "-B", "-c", script], cwd=tmp_path,
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert list(tmp_path.iterdir()) == []
