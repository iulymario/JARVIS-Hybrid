"""Explicit, local-only integration validation; never uses the real SQLite file."""
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import requests
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from jarvis_hybrid.bridges.ollama import OllamaClient
from jarvis_hybrid.config import Settings
from jarvis_hybrid.core.controller import Controller
from jarvis_hybrid.core.engine import Mode
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.storage.database import Database
from jarvis_hybrid.ui.main_window import MainWindow
from jarvis_hybrid.ui.operations import State


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    base = ROOT / ".test-runs"
    base.mkdir(exist_ok=True)
    artifacts = ROOT / "artifacts"
    artifacts.mkdir(exist_ok=True)
    # Deliberately retained for diagnosis; never removes user or previous test data.
    directory = Path(tempfile.mkdtemp(prefix="ai-integration-", dir=base))
    settings = Settings.from_env(directory)
    db = Database(settings.database)
    db.initialize()
    controller = Controller(settings, db, OllamaClient(settings.model, settings.engine), SecurityGate())
    app = QApplication([])
    window = MainWindow(controller)
    window.show()
    events, ticks = [], []
    window.operations.progress.connect(lambda event: events.append((time.monotonic(), event)))
    heartbeat = QTimer()
    heartbeat.setInterval(20)
    heartbeat.timeout.connect(lambda: ticks.append(time.monotonic()))
    heartbeat.start()

    def wait(predicate, timeout=200):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            app.processEvents()
            if predicate():
                return
            time.sleep(0.005)
        raise AssertionError("Integration timeout")

    def settle():
        deadline = time.monotonic() + 0.3
        wait(lambda: time.monotonic() >= deadline)

    report = {"modes": {}, "temp_data": str(directory), "screenshots": []}
    try:
        wait(lambda: window.history_loaded and window.worker is None)
        for mode, prompt in (
            (Mode.FAST, "Salut! Răspunde într-o singură propoziție scurtă în română."),
            (Mode.DEEP, "Care este rezultatul lui 17 × 6? Explică foarte scurt."),
        ):
            window.mode_selector.setCurrentText(mode.value)
            wait(lambda: window.worker is None)
            start = time.monotonic()
            first = len(events)
            tick_start = len(ticks)
            window.submit(prompt)
            wait(lambda: window.worker is None)
            observed = events[first:]
            fragments = [(when, event) for when, event in observed if event.get("text")]
            rows = db.recent_history(metadata=True)
            success = (window.operations.state == State.IDLE
                       and rows[-1]["role"] == "assistant"
                       and rows[-1]["mode"] == mode.value)
            report["modes"][mode.value] = {
                "passed": success,
                "model": controller.selected_model,
                "elapsed_seconds": round(time.monotonic() - start, 2),
                "first_fragment_seconds": round(fragments[0][0] - start, 2) if fragments else None,
                "fragment_events": len(fragments),
                "statuses": list(dict.fromkeys(event["status"] for _, event in observed)),
                "heartbeat_ticks": len(ticks) - tick_start,
                "response": rows[-1]["content"] if success else None,
                "thinking_chars": len(rows[-1].get("thinking", "")) if success else None,
                "ui_message": window.status_detail.text(),
            }
            print(mode.value, json.dumps(report["modes"][mode.value], ensure_ascii=False), flush=True)
            assert success, window.status_detail.text()
            assert fragments and len(ticks) > tick_start
            # Exact logical sizes, including high-DPI rendering on the host.
            for width, height in ((1920, 1080), (1280, 800)):
                window.setMinimumSize(width, height)
                window.resize(width, height)
                settle()
                assert window.scroll.horizontalScrollBar().maximum() == 0
                image = window.grab()
                name = f"phase13-{mode.value.lower()}-{width}x{height}.png"
                assert image.save(str(artifacts / name))
                report["screenshots"].append({
                    "file": name, "logical_size": [window.width(), window.height()],
                    "image_pixels": [image.width(), image.height()],
                    "device_pixel_ratio": image.devicePixelRatio(),
                })
                window.setMinimumSize(760, 600)

        window.mode_selector.setCurrentText("FAST")
        wait(lambda: window.worker is None)
        first = len(events)
        window.submit("Scrie o listă cu 30 de idei scurte pentru organizarea cursurilor universitare.")
        wait(lambda: any(event.get("text") for _, event in events[first:]) or window.worker is None)
        assert window.worker is not None, "Response finished too quickly for cancellation test"
        window.stop_button.click()
        text_after_stop = window.chat.toPlainText()
        wait(lambda: window.worker is None)
        assert window.operations.state == State.STOPPED
        assert text_after_stop == window.chat.toPlainText()
        assert db.recent_history()[-1]["role"] == "user"
        assert not window.button.isEnabled()
        report["stop_during_real_stream"] = "PASS"
        window.reset_button.click()
        wait(lambda: window.worker is None)
        assert window.button.isEnabled()
        report["reset"] = "PASS"
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(settings.engine.endpoint + "/api/ps", timeout=5, allow_redirects=False)
            response.raise_for_status()
            report["loaded_models_after_switch"] = [m["name"] for m in response.json()["models"]]
        assert not ({settings.engine.fast_model, settings.engine.deep_model}
                    <= set(report["loaded_models_after_switch"]))
        report["system_sample"] = window.monitor.sample()
        report["maximum_heartbeat_gap_seconds"] = round(max(
            (b-a for a, b in zip(ticks, ticks[1:])), default=0), 3)
        report["passed"] = True
    except Exception as exc:
        report["passed"] = False
        report["failure"] = str(exc)
        raise
    finally:
        window.close()
        heartbeat.stop()
        (artifacts / "phase13-validation.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("Report:", artifacts / "phase13-validation.json", flush=True)


if __name__ == "__main__":
    main()
