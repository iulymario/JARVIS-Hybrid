"""Use a unique, workspace-local pytest temp directory on every invocation."""
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
base = root / ".test-runs"
base.mkdir(exist_ok=True)
directory = tempfile.mkdtemp(prefix="pytest-", dir=base)
raise SystemExit(subprocess.call(
    [sys.executable, "-m", "pytest", "-q", f"--basetemp={directory}", *sys.argv[1:]],
    cwd=root,
))
