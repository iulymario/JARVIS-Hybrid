"""Explicit live checks with isolated SQLite; writes a new phase-specific report."""
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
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
    directory = Path(tempfile.mkdtemp(prefix='language-live-', dir=ROOT / '.test-runs'))
    settings = Settings.from_env(directory)
    db = Database(settings.database)
    db.initialize()
    controller = Controller(settings, db, OllamaClient(engine=settings.engine), SecurityGate())
    app = QApplication([])
    window = MainWindow(controller)
    window.show()
    ticks, events = [], []
    timer = QTimer()
    timer.setInterval(20)
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start()
    window.operations.progress.connect(events.append)
    report = {'temporary_data': str(directory), 'modes': {}}

    def wait(predicate, seconds=200):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            app.processEvents()
            if predicate():
                return
            time.sleep(.005)
        raise TimeoutError('UI validation deadline')

    try:
        wait(lambda: window.history_loaded and window.worker is None)
        for mode, prompt in [('FAST', 'Salut! Răspunde într-o propoziție.'),
                             ('DEEP', 'Calculează 17 × 6. Răspunde foarte scurt în română.')]:
            window.mode_selector.setCurrentText(mode)
            wait(lambda: window.worker is None)
            start = time.monotonic()
            window.submit(prompt)
            wait(lambda: window.worker is None)
            row = db.recent_history(metadata=True)[-1]
            ok = window.operations.state == State.IDLE and row['role'] == 'assistant'
            report['modes'][mode] = {'passed': ok, 'seconds': time.monotonic() - start,
                                     'last_row': row, 'status': window.status_detail.text(),
                                     'diagnostic_hidden': not window.diagnostics.isVisible(),
                                     'thinking_absent_from_chat': not row.get('thinking') or row['thinking'] not in window.chat.toPlainText()}
            print(mode, ok, flush=True)
        window.mode_selector.setCurrentText('FAST')
        wait(lambda: window.worker is None)
        events.clear()
        window.submit('Scrie 30 de idei pentru organizarea cursurilor universitare.')
        wait(lambda: any(e.get('text') for e in events) or window.worker is None)
        assert window.worker is not None, 'Generation ended before stop could be exercised'
        window.stop_button.click()
        stopped_text = window.chat.toPlainText()
        wait(lambda: window.worker is None)
        assert window.operations.state == State.STOPPED and not window.button.isEnabled()
        assert window.chat.toPlainText() == stopped_text
        assert db.recent_history()[-1]['role'] == 'user'
        report['emergency_stop'] = True
        window.reset_button.click()
        wait(lambda: window.worker is None)
        assert window.button.isEnabled()
        report['reset'] = True
        for width, height in [(1920, 1080), (1366, 768), (760, 600)]:
            window.resize(width, height)
            for _ in range(5):
                app.processEvents()
            assert window.scroll.horizontalScrollBar().maximum() == 0
        report['sizes'] = True
        report['monitor'] = window.monitor.sample()
        report['heartbeat_max_gap_s'] = max((b-a for a,b in zip(ticks,ticks[1:])), default=0)
        report['heartbeat_ticks'] = len(ticks)
        window.grab().save(str(ROOT / 'artifacts/language-ui-1410.png'))
        report['passed'] = all(r['passed'] and r['thinking_absent_from_chat'] for r in report['modes'].values())
    except Exception as exc:
        report.update(passed=False, error=str(exc))
    finally:
        window.close()
        timer.stop()
        (ROOT / 'artifacts/language-ui-1410.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
