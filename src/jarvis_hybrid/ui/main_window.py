from pathlib import Path
import time

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QFileDialog, QMainWindow, QMessageBox
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.core.engine import Mode
from jarvis_hybrid.services.system_monitor import SystemMonitor
from jarvis_hybrid.ui.command_center import build_command_center, reflow_dashboard
from jarvis_hybrid.ui.navigation import SECTIONS
from jarvis_hybrid.ui.operations import Operations, State


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.operations = Operations(getattr(controller, "gate", SecurityGate()), self)
        self.approval_box = None
        self.approval_request = None
        self.closed = False
        self.history_loaded = False
        self.active_request = None
        self.streamed = False
        self.stream_channel = None
        self.response_started = None
        self.compact = None
        self.setWindowTitle("JARVIS • Command Center — Faza 1.4")
        self.resize(1600, 900)
        self.setMinimumSize(760, 600)
        self.setStyleSheet(Path(__file__).with_name("theme.qss").read_text(encoding="utf-8-sig"))
        build_command_center(self)
        self.entry.returnPressed.connect(self.send)
        self.button.clicked.connect(self.send)
        self.operations.state_changed.connect(self.on_state)
        self.operations.result.connect(self.on_result)
        self.operations.failed.connect(self.on_error)
        self.operations.approval.connect(self.show_approval)
        self.operations.progress.connect(self.on_progress)
        self.operations.availability.connect(self.update_controls)
        self.mode_selector.currentTextChanged.connect(self.change_mode)
        self.monitor = SystemMonitor()
        self.monitor_timer = QTimer(self)
        self.monitor_timer.setInterval(1500)
        self.monitor_timer.timeout.connect(self.update_monitor)
        self.monitor_timer.start()
        self.clock_timer = QTimer(self)
        self.clock_timer.setInterval(1000)
        self.clock_timer.timeout.connect(self.update_clock)
        self.clock_timer.start()
        self.update_clock()
        self.update_monitor()
        self.reflow()
        self.update_controls()
        self.say("JARVIS", "Command Center pregătit. /help afișează comenzile locale.")
        if hasattr(controller, "snapshot"):
            QTimer.singleShot(0, self.load_snapshot)

    def select_nav(self, selected_name):
        index = SECTIONS.index(selected_name)
        self.nav_buttons[index].setChecked(True)
        self.selected_section = selected_name
        self.section_stack.setCurrentIndex(index)
        self.reflow()
        if selected_name == "Chat":
            self.entry.setFocus()

    def update_clock(self):
        now = QDateTime.currentDateTime()
        self.date_label.setText(now.toString("dd MMM yyyy"))
        self.clock_label.setText(now.toString("HH:mm:ss"))

    @property
    def worker(self):
        return self.operations.worker

    def reflow(self):
        reflow_dashboard(self)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "grid"):
            self.reflow()

    def say(self, author, text):
        self.chat.moveCursor(QTextCursor.MoveOperation.End)
        style = QTextCharFormat()
        style.setForeground(QColor("#FFC83D" if author == "Tu" else "#00D9FF"))
        style.setFontWeight(600)
        self.chat.setCurrentCharFormat(style)
        self.chat.insertPlainText(f"{author}: ")
        style.setForeground(QColor("#D5E4EC"))
        style.setFontWeight(400)
        self.chat.setCurrentCharFormat(style)
        self.chat.insertPlainText(f"{text}\n\n")
        self.chat.ensureCursorVisible()

    def load_snapshot(self):
        if not self.closed:
            controller = self.controller
            def work(token, confirm):
                result = {"snapshot": controller.snapshot(token)}
                if hasattr(controller.model, "available"):
                    try:
                        result["availability"] = controller.verify_model(token)
                    except Exception as exc:
                        token.check()
                        result["model_error"] = str(exc)
                return result
            self.operations.start(State.EXECUTING, work)

    def change_mode(self, mode):
        if not hasattr(self.controller, "set_mode"):
            return
        if self.worker is not None or self.operations.stopped:
            self.mode_selector.blockSignals(True)
            self.mode_selector.setCurrentText(self.controller.mode.value)
            self.mode_selector.blockSignals(False)
            return
        self.controller.set_mode(Mode(mode))
        self.active_request = None
        self.model_label.setText(f"{self.controller.selected_model} • verificare în curs")
        self.generation_status.setText("Loading — verificare")
        controller = self.controller
        self.operations.start(State.EXECUTING, lambda token, confirm:
                              {"availability": controller.verify_model(token)})

    def prepare_task(self):
        self.entry.setText("/task add ")
        self.entry.setFocus()

    def send(self):
        self.submit(self.entry.text())

    def submit(self, message):
        message = message.strip()
        if not message or self.worker is not None or self.operations.stopped:
            return
        folder = ""
        if message.lower() == "/project":
            folder = QFileDialog.getExistingDirectory(self, "Selectează proiectul")
            if not folder:
                return
        self.entry.clear()
        self.active_request = None
        self.streamed = False
        self.stream_channel = None
        if not message.startswith("/") and hasattr(self.controller, "request"):
            try:
                self.active_request = self.controller.request(message)
            except ValueError as exc:
                self.on_error(str(exc))
                self.operations.set_state(State.ERROR)
                return
            self.response_started = time.monotonic()
            self.generation_status.setText("Loading")
            self.model_label.setText(f"{self.active_request.model} • {self.active_request.mode.value}")
        self.say("Tu", message)
        self.status_detail.setText("Comandă locală în curs…" if message.startswith("/") else "Se așteaptă răspunsul modelului local…")
        controller = self.controller
        request = self.active_request
        def work(token, confirm):
            if message.startswith("/"):
                text = controller.command(message, lambda: folder, confirm, token)
            else:
                text = (controller.chat(message, token, request=request) if request
                        else controller.chat(message, token))
            token.check()
            result = {"text": text}
            if request:
                result["request"] = request
            if hasattr(controller, "snapshot"):
                result["snapshot"] = controller.snapshot(token)
            return result
        self.operations.start(State.EXECUTING if message.startswith("/") else State.THINKING, work)

    def on_result(self, result):
        request = result.get("request")
        if request and (request != self.active_request or not self.controller.request_current(request)):
            return
        availability = result.get("availability")
        if availability and availability["revision"] == self.controller.revision:
            self.model_label.setText(f'{availability["model"]} • {availability["mode"]}')
            self.generation_status.setText("Ready — instalat")
        if "model_error" in result:
            self.generation_status.setText("Error")
            self.operations.set_state(State.ERROR)
            self.status_detail.setText(result["model_error"])
        snapshot = result.get("snapshot")
        if snapshot:
            self.project_label.setText(snapshot["project"])
            self.tasks_text.setPlainText(snapshot["tasks"])
            self.history_count_label.setText(f'{len(snapshot["history"])} mesaje în ultima citire')
            if not self.history_loaded:
                self.history_loaded = True
                if snapshot["history"]:
                    self.say("ISTORIC", "Ultimele mesaje salvate local")
                    for row in snapshot["history"]:
                        if row.get("thinking"):
                            self.say("RAȚIONAMENT SALVAT", row["thinking"])
                        author = "Tu" if row["role"] == "user" else f'JARVIS {row.get("model", "")}'
                        self.say(author, row["content"])
        if "text" in result:
            if not (request and self.streamed):
                self.say("JARVIS", result["text"])
            else:
                self.chat.moveCursor(QTextCursor.MoveOperation.End)
                self.chat.insertPlainText("\n\n")
            if request:
                self.generation_status.setText(f"Ready • {time.monotonic() - self.response_started:.1f}s")
        if "model_error" not in result:
            self.status_detail.setText("Operațiune locală finalizată.")

    def on_progress(self, event):
        request = event.get("request")
        if (not request or request != self.active_request or self.operations.stopped
                or not self.controller.request_current(request)):
            return
        self.generation_status.setText(event["status"])
        fragment = event.get("text")
        if fragment:
            channel = event["channel"]
            self.chat.moveCursor(QTextCursor.MoveOperation.End)
            if not self.streamed:
                self.chat.insertPlainText(f"JARVIS [{request.mode.value} / {request.model}]:\n")
            if channel != self.stream_channel:
                if channel == "thinking":
                    self.chat.insertPlainText("[Raționament transmis de model]\n")
                elif self.stream_channel == "thinking":
                    self.chat.insertPlainText("\n[Răspuns]\n")
            self.chat.insertPlainText(fragment)
            self.chat.ensureCursorVisible()
            self.streamed = True
            self.stream_channel = channel

    def on_error(self, message):
        self.generation_status.setText("Error")
        if self.streamed:
            self.say("SYSTEM", "Răspuns incomplet — nu a fost salvat ca răspuns final.")
        self.say("JARVIS", f"Eroare: {message}")
        self.status_detail.setText(f"Eroare: {message}")

    def on_state(self, state):
        self.status.setText(state.value)
        self.globe.set_state(state)
        for name, item in self.state_labels.items():
            item.setProperty("active", name == state.value)
            item.style().unpolish(item)
            item.style().polish(item)
            item.update()

    def update_controls(self):
        available = not self.operations.stopped and self.worker is None
        self.entry.setEnabled(available)
        self.button.setEnabled(available)
        self.mode_selector.setEnabled(available)
        for button in self.quick_buttons:
            button.setEnabled(available)
        self.reset_button.setEnabled(self.operations.stopped and self.worker is None)
        if self.operations.stopped:
            pending = " Workerul încă se încheie; rezultatul va fi ignorat." if self.worker else " Poți reseta operațiunile."
            self.status_detail.setText("STOPPED — operațiuni noi blocate." + pending)
        if available:
            self.entry.setFocus()

    def show_approval(self, request):
        if self.operations.stopped:
            request.answer(False)
            return
        box = QMessageBox(self)
        box.setWindowTitle("Security Gate / Confirmare")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(f"{request.action.kind}\n{request.action.target}")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setWindowModality(Qt.WindowModality.NonModal)
        self.approval_box, self.approval_request = box, request
        def answered(result):
            request.answer(result == QMessageBox.StandardButton.Yes and not self.operations.stopped)
            self.approval_box = self.approval_request = None
            box.deleteLater()
        box.finished.connect(answered)
        box.show()

    def emergency_stop(self):
        self.operations.stop()
        self.generation_status.setText("Stopped")
        if self.approval_box:
            self.approval_box.reject()
        self.say("SYSTEM", "Emergency Stop activ. Rezultatele întârziate sunt ignorate. Aplicațiile deja deschise rămân deschise.")

    def reset_operations(self):
        if self.operations.reset():
            self.status_detail.setText("Resetare explicită efectuată. Operațiunile locale sunt disponibile.")
            self.load_snapshot()

    def update_monitor(self):
        try:
            data = self.monitor.sample()
            self.cpu_label.setText("CPU  — prima măsurare" if data["cpu"] is None else f'CPU  {data["cpu"]:.1f}%')
            self.cpu_bar.setValue(round(data["cpu"] or 0))
            self.ram_label.setText(f'RAM  {data["ram"]:.1f}%')
            self.ram_bar.setValue(round(data["ram"]))
            self.memory_label.setText(f'{data["used_gb"]:.1f} / {data["total_gb"]:.1f} GB utilizați')
            self.monitor_detail.setText("psutil / actual system measurements")
        except Exception as exc:
            self.cpu_label.setText("CPU  — indisponibil")
            self.ram_label.setText("RAM  — indisponibil")
            self.cpu_bar.setValue(0)
            self.ram_bar.setValue(0)
            self.memory_label.setText("Măsurători indisponibile")
            self.monitor_detail.setText(str(exc))

    def closeEvent(self, event):
        self.closed = True
        self.operations.close()
        if self.approval_box:
            self.approval_box.reject()
        self.monitor_timer.stop()
        self.clock_timer.stop()
        self.globe.timer.stop()
        event.accept()
