from PySide6.QtWidgets import QApplication
from jarvis_hybrid.ui.main_window import MainWindow


def test_worker_failure_restores_input():
    import time
    app = QApplication.instance() or QApplication([])
    class FailingController:
        def chat(self, message, token=None):
            raise RuntimeError("storage unavailable")
    window = MainWindow(FailingController())
    window.entry.setText("hello")
    window.send()
    deadline = time.monotonic() + 5
    while window.worker is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert window.worker is None
    assert window.entry.isEnabled()
    assert window.button.isEnabled()
    assert "storage unavailable" in window.chat.toPlainText()
    window.close()
