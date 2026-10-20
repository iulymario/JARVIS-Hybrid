"""Source-checkout launcher; importing this file does not start the app."""
from pathlib import Path
import sys


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from jarvis_hybrid.app import main as run
    return run()


if __name__ == "__main__":
    raise SystemExit(main())
