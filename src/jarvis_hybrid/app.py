import argparse
import sys
import tempfile
from pathlib import Path

from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.bridges.ollama import OllamaClient
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.storage.database import Database


def main(argv=None):
    parser = argparse.ArgumentParser(description="JARVIS Hybrid")
    parser.add_argument("--data-dir", type=Path, help="Director alternativ pentru date")
    parser.add_argument("--smoke-test", action="store_true", help="Pornește UI cu date temporare și închide automat")
    args = parser.parse_args(argv)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from jarvis_hybrid.ui.main_window import MainWindow

    temporary = tempfile.TemporaryDirectory(prefix="jarvis-smoke-") if args.smoke_test else None
    try:
        settings = Settings.from_env(Path(temporary.name) if temporary else args.data_dir)
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        database = Database(settings.database)
        database.initialize()
        app = QApplication([sys.argv[0]])
        window = MainWindow(Controller(settings, database, OllamaClient(settings.model, settings.engine), SecurityGate()))
        window.show()
        if args.smoke_test:
            def send_help():
                if window.worker is not None:
                    QTimer.singleShot(50, send_help)
                    return
                window.entry.setText("/help")
                window.send()
                QTimer.singleShot(100, verify)

            def verify():
                if window.worker is not None:
                    QTimer.singleShot(50, verify)
                    return
                if "/task add" not in window.chat.toPlainText() or not window.isVisible():
                    app.exit(1)
                    return
                print("STARTUP_OK: window visible, event loop active, /help functional", flush=True)
                window.close()
            QTimer.singleShot(500, send_help)
            QTimer.singleShot(15000, lambda: app.exit(2))
        return app.exec()
    finally:
        if temporary:
            temporary.cleanup()
