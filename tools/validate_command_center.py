"""Phase 1.4 visual/live check using dedicated temporary data, never the user's DB."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psutil
from PySide6.QtCore import QTimer, qInstallMessageHandler
from PySide6.QtWidgets import QApplication
from jarvis_hybrid.bridges.ollama import OllamaClient
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.ui.main_window import MainWindow
from jarvis_hybrid.ui.navigation import SECTIONS
from jarvis_hybrid.ui.operations import State


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--live-ollama", action="store_true")
    args = parser.parse_args()
    base = ROOT / ".test-runs"
    base.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="phase14-", dir=base))
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    real_database = ROOT / "jarvis_memory.sqlite3"
    def data_hash():
        return hashlib.sha256(real_database.read_bytes()).hexdigest() if real_database.exists() else None
    before_hash = data_hash()
    settings = Settings.from_env(directory)
    database = Database(settings.database)
    database.initialize()
    controller = Controller(settings, database, OllamaClient(settings.model, settings.engine), SecurityGate())
    app = QApplication([])
    warnings = []
    previous_handler = qInstallMessageHandler(lambda kind, context, message: warnings.append(message))
    window = MainWindow(controller)
    window.show()
    ticks, events = [], []
    heartbeat = QTimer()
    heartbeat.setInterval(20)
    heartbeat.timeout.connect(lambda: ticks.append(time.monotonic()))
    heartbeat.start()
    window.operations.progress.connect(events.append)
    report = {"screenshots": [], "modes": {}, "temporary_data": str(directory)}

    def wait(predicate, seconds=200):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            app.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        raise AssertionError("Validation timed out")

    def settle(seconds=0.3):
        target = time.monotonic() + seconds
        wait(lambda: time.monotonic() >= target)

    try:
        wait(lambda: window.history_loaded and window.worker is None)
        window.submit("/task add Validare HUD - date temporare")
        wait(lambda: window.worker is None)
        assert "Validare HUD" in window.tasks_text.toPlainText()
        window.submit("/task done 1")
        wait(lambda: window.worker is None)
        assert "[x]" in window.tasks_text.toPlainText()
        for width, height in ((1600, 900), (1366, 768), (760, 600)):
            window.setMinimumSize(width, height)
            window.resize(width, height)
            window.select_nav("Dashboard")
            window.scroll.verticalScrollBar().setValue(0)
            settle()
            for name in SECTIONS:
                window.select_nav(name)
                app.processEvents()
                assert sum(b.isChecked() for b in window.nav_buttons) == 1
                assert window.section_scrolls[name].horizontalScrollBar().maximum() == 0
                assert window.rect().contains(window.entry.mapTo(window, window.entry.rect().bottomRight()))
                assert window.rect().contains(window.stop_button.mapTo(window, window.stop_button.rect().bottomRight()))
            window.select_nav("Dashboard")
            settle()
            filename = f"command-center-{width}x{height}.png"
            image = window.grab()
            assert image.save(str(artifacts / filename))
            report["screenshots"].append({
                "file": filename, "logical_size": [window.width(), window.height()],
                "pixels": [image.width(), image.height()], "dpr": image.devicePixelRatio(),
            })
            window.setMinimumSize(760, 600)
        window.resize(1366, 768)
        window.select_nav("Calendar")
        settle()
        window.grab().save(str(artifacts / "command-center-calendar.png"))
        report["navigation_and_sizes"] = "PASS"
        window.select_nav("Dashboard")
        process = psutil.Process()
        process.cpu_percent(None)
        settle(3)
        report["idle_process_cpu_one_core_scale"] = process.cpu_percent(None)
        report["process_rss_mb"] = round(process.memory_info().rss / 1024**2, 1)
        report["system_sample"] = window.monitor.sample()

        if args.live_ollama:
            for mode, prompt in (
                ("FAST", "Salut! Răspunde în română într-o singură propoziție scurtă."),
                ("DEEP", "Cât este 17 × 6? Explică foarte scurt."),
            ):
                window.mode_selector.setCurrentText(mode)
                wait(lambda: window.worker is None)
                first = len(events)
                started = time.monotonic()
                window.submit(prompt)
                wait(lambda: any(e.get("text") for e in events[first:]) or window.worker is None)
                if window.worker:
                    window.select_nav("Memory")
                    app.processEvents()
                    window.select_nav("Chat")
                wait(lambda: window.worker is None)
                assert window.operations.state == State.IDLE, window.status_detail.text()
                last = database.recent_history(metadata=True)[-1]
                assert last["role"] == "assistant" and last["mode"] == mode
                report["modes"][mode] = {
                    "passed": True, "model": last["model"],
                    "seconds": round(time.monotonic() - started, 2),
                    "stream_fragments": sum(bool(e.get("text")) for e in events[first:]),
                    "response": last["content"],
                }
                print(mode, json.dumps(report["modes"][mode], ensure_ascii=False), flush=True)
            window.mode_selector.setCurrentText("FAST")
            wait(lambda: window.worker is None)
            first = len(events)
            window.submit("Scrie 30 de idei pentru organizarea cursurilor universitare.")
            wait(lambda: any(e.get("text") for e in events[first:]) or window.worker is None)
            assert window.worker is not None
            window.select_nav("Tools")
            window.stop_button.click()
            text = window.chat.toPlainText()
            wait(lambda: window.worker is None)
            assert text == window.chat.toPlainText()
            assert database.recent_history()[-1]["role"] == "user"
            report["stop_during_stream_on_tools_page"] = "PASS"
        else:
            window.stop_button.click()
        assert window.operations.state == State.STOPPED
        window.reset_button.click()
        wait(lambda: window.worker is None)
        assert window.button.isEnabled()
        report["reset"] = "PASS"
        report["max_heartbeat_gap_seconds"] = round(max(
            (b-a for a, b in zip(ticks, ticks[1:])), default=0), 3)
        report["warnings"] = warnings
        assert not warnings, warnings
        assert data_hash() == before_hash, "User database changed during validation"
        report["user_database_unchanged"] = True
        report["passed"] = True
    except Exception as exc:
        report["passed"] = False
        report["error"] = str(exc)
        raise
    finally:
        window.close()
        heartbeat.stop()
        qInstallMessageHandler(previous_handler)
        report["timers_stopped"] = all(not timer.isActive() for timer in (
            window.globe.timer, window.clock_timer, window.monitor_timer, window.operations.timer))
        (artifacts / "phase14-validation.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Report:", artifacts / "phase14-validation.json", flush=True)


if __name__ == "__main__":
    main()
