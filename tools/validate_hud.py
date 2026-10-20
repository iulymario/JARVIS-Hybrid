"""Opt-in live desktop validation, with temporary SQLite and screenshots.

Run: .venv\\Scripts\\python.exe tools\\validate_hud.py --live-ollama
Never opens, scans or modifies Academic Hub.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psutil
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from jarvis_hybrid.bridges.ollama import OllamaClient
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.ui.main_window import MainWindow
from jarvis_hybrid.ui.operations import State


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-ollama", action="store_true")
    args = parser.parse_args()
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    app = QApplication([])
    heartbeats = []
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(lambda: heartbeats.append(time.monotonic()))
    timer.start()

    def pump_until(predicate, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        raise AssertionError("Validation timed out")

    def settle(seconds=0.3):
        end = time.monotonic() + seconds
        pump_until(lambda: time.monotonic() >= end, seconds + 5)

    report = {"screenshots": [], "network_chat_tested": args.live_ollama}
    with tempfile.TemporaryDirectory(prefix="jarvis-hud-validation-") as directory:
        settings = Settings(Path(directory))
        db = Database(settings.database)
        db.initialize()
        controller = Controller(settings, db, OllamaClient(settings.model, settings.engine), SecurityGate())
        window = MainWindow(controller)
        window.show()
        pump_until(lambda: window.history_loaded and window.worker is None)

        # Tasks operate on the temporary database, not the user's persisted data.
        window.submit("/task add Verificare HUD / date temporare")
        pump_until(lambda: window.worker is None)
        assert "Verificare HUD" in window.tasks_text.toPlainText()
        window.submit("/task done 1")
        pump_until(lambda: window.worker is None)
        assert "[x]" in window.tasks_text.toPlainText()

        if args.live_ollama:
            before = len(heartbeats)
            start = time.monotonic()
            window.submit("Răspunde în română doar cu: Salut! /no_think")
            assert window.operations.state == State.THINKING
            pump_until(lambda: window.worker is None, 200)
            assert window.operations.state == State.IDLE, window.status_detail.text()
            assert db.recent_history()[-1]["role"] == "assistant"
            report["ollama_response"] = db.recent_history()[-1]["content"]
            report["ollama_seconds"] = round(time.monotonic() - start, 2)
            report["heartbeats_during_chat"] = len(heartbeats) - before
            assert report["heartbeats_during_chat"] > 0

        process = psutil.Process()
        process.cpu_percent(None)
        settle(3)
        report["hud_process_cpu_percent_one_core_scale"] = process.cpu_percent(None)
        report["hud_process_rss_mb"] = round(process.memory_info().rss / 1024**2, 1)
        report["system_sample"] = window.monitor.sample()
        window.update_monitor()
        for width, height in ((1920, 1080), (1280, 800), (1000, 760), (800, 600)):
            window.setMinimumSize(width, height)
            window.resize(width, height)
            window.scroll.verticalScrollBar().setValue(0)
            settle()
            assert window.scroll.horizontalScrollBar().maximum() == 0
            path = artifacts / f"hud-{width}x{height}.png"
            assert window.grab().save(str(path))
            report["screenshots"].append(path.name)
            window.setMinimumSize(760, 600)
        window.scroll.verticalScrollBar().setValue(window.scroll.verticalScrollBar().maximum())
        settle()
        window.grab().save(str(artifacts / "hud-800x600-chat.png"))

        window.stop_button.click()
        assert window.operations.state == State.STOPPED
        assert not window.button.isEnabled()
        window.submit("must not start")
        assert window.worker is None
        report["emergency_stop_idle"] = "PASS"
        window.reset_button.click()
        pump_until(lambda: window.worker is None)
        assert window.operations.state == State.IDLE
        report["explicit_reset"] = "PASS"
        if args.live_ollama:
            count = len(db.recent_history())
            window.submit("Răspunde cu un singur cuvânt: bine. /no_think")
            # Wait until the actual chat request has been registered locally.
            pump_until(lambda: len(db.recent_history()) > count)
            window.stop_button.click()
            pump_until(lambda: window.worker is None, 200)
            assert window.operations.state == State.STOPPED
            assert db.recent_history()[-1]["role"] == "user"
            assert not window.button.isEnabled()
            report["emergency_stop_real_chat_late_result"] = "PASS"
        report["maximum_heartbeat_gap_seconds"] = round(max(
            (b - a for a, b in zip(heartbeats, heartbeats[1:])), default=0), 3)
        window.close()
        app.processEvents()
    timer.stop()
    (artifacts / "hud-validation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
