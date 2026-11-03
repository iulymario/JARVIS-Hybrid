from __future__ import annotations

from pathlib import Path
import time

from PySide6.QtCore import QDateTime, Qt, QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QMainWindow, QMessageBox, QPushButton, QTextEdit, QVBoxLayout
)
from jarvis_hybrid.core.reasoning import final_text
from jarvis_hybrid.security.gate import SecurityGate
from jarvis_hybrid.core.engine import Mode
from jarvis_hybrid.services.system_monitor import SystemMonitor
from jarvis_hybrid.ui.command_center import build_command_center, reflow_dashboard
from jarvis_hybrid.ui.navigation import SECTIONS
from jarvis_hybrid.ui.operations import Operations, State
from jarvis_hybrid.ui.design import CYAN, GOLD, stylesheet


class MainWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self.operations = Operations(getattr(controller, "gate", SecurityGate()), self)
        self.approval_box = None
        self.approval_request = None
        self.approved_test_request = None
        self.test_execution_state = None
        self.closed = False
        self.history_loaded = False
        self.active_request = None
        self.streamed = False
        self.stream_channel = None
        self.response_started = None
        self.compact = None
        self._raw_tasks = ""
        self.setWindowTitle("JARVIS • Command Center")
        self.resize(1600, 900)
        self.setMinimumSize(760, 600)
        self.setStyleSheet(stylesheet())
        build_command_center(self)

        from jarvis_hybrid.ui.components import label
        if not hasattr(self, "execute_approved_button"):
            self.test_execution_status = label("Test Sandbox • Idle", "gold")
            self.test_execution_detail = label("tests.execute blocat în SecurityGate (Faza 2.2D)", "muted")
            self.execute_approved_button = QPushButton("Execută test aprobat…")
            self.execute_approved_button.setEnabled(False)
            self.execute_approved_button.setToolTip("Execută testul aprobat uman în AppContainer + Job Object")
            self.execute_approved_button.clicked.connect(self.run_approved_test)
        else:
            try:
                self.execute_approved_button.clicked.disconnect()
            except RuntimeError:
                pass
            self.execute_approved_button.clicked.connect(self.run_approved_test)

        self.diagnostics = QDialog(self)
        self.diagnostics.setWindowTitle('Diagnostic AI — raționament brut, nu răspuns final')
        self.diagnostics.resize(650, 400)
        diagnostic_layout = QVBoxLayout(self.diagnostics)
        self.thinking_view = QTextEdit()
        self.thinking_view.setReadOnly(True)
        diagnostic_layout.addWidget(self.thinking_view)
        self.diagnostic_button = QPushButton('Diagnostic AI…')
        self.statusBar().addPermanentWidget(self.diagnostic_button)
        self.diagnostic_button.clicked.connect(self.diagnostics.show)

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
        self.update_memory_stats()
        self.reflow()
        self.update_controls()
        self.say("JARVIS", "Command Center pregătit. /help afișează comenzile locale.")
        if hasattr(controller, "snapshot"):
            QTimer.singleShot(0, self.load_snapshot)

    @property
    def reduce_motion(self) -> bool:
        return self.globe.reduce_motion

    @reduce_motion.setter
    def reduce_motion(self, value: bool) -> None:
        self.globe.reduce_motion = value
        if hasattr(self, "memory_wave"):
            self.memory_wave.reduce_motion = value
        if hasattr(self, "reduce_motion_checkbox"):
            if self.reduce_motion_checkbox.isChecked() != bool(value):
                self.reduce_motion_checkbox.setChecked(bool(value))

    def select_nav(self, selected_name):
        index = SECTIONS.index(selected_name)
        self.nav_buttons[index].setChecked(True)
        self.selected_section = selected_name
        self.section_stack.setCurrentIndex(index)
        self.reflow()
        if selected_name == "Chat":
            self.entry.setFocus()
        elif selected_name == "Agents":
            self.refresh_agents_workspace()
        elif selected_name == "Tasks":
            self.refresh_tasks_workspace(self._raw_tasks)

    def update_clock(self):
        now = QDateTime.currentDateTime()
        self.date_label.setText(now.toString("dddd, dd MMMM yyyy"))
        self.clock_label.setText(now.toString("HH:mm:ss"))
        if hasattr(self, "memory_wave"):
            if not getattr(self.memory_wave, "reduce_motion", False):
                self.memory_wave.phase += 0.25
                self.memory_wave.update()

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
        style.setForeground(QColor(GOLD if author == "Tu" else CYAN))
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
        self.operations.start(
            State.EXECUTING,
            lambda token, confirm: {"availability": controller.verify_model(token)},
        )

    def prepare_task(self):
        self.entry.setText("/task add ")
        self.entry.setFocus()

    def has_valid_test_approval(self) -> bool:
        req = self.approved_test_request
        if not isinstance(req, dict) or req.get("status") != "approved" or req.get("ticket_id") is not None:
            return False
        expires = req.get("expires_at")
        return isinstance(expires, (int, float)) and expires > time.time()

    def run_approved_test(self):
        if not self.has_valid_test_approval() or self.worker is not None or self.operations.stopped:
            return
        req_id = self.approved_test_request["request_id"]
        self.submit(f"/tests execute {req_id}")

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
        self.thinking_view.clear()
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
        self.status_detail.setText(
            "Comandă locală în curs…" if message.startswith("/") else "Se așteaptă răspunsul modelului local…"
        )
        controller = self.controller
        request = self.active_request

        def work(token, confirm):
            if message.startswith("/"):
                text = controller.command(message, lambda: folder, confirm, token)
            else:
                text = (
                    controller.chat(message, token, request=request)
                    if request
                    else controller.chat(message, token)
                )
            token.check()
            result = {"text": text}
            if request:
                result["request"] = request
            if hasattr(controller, "snapshot"):
                result["snapshot"] = controller.snapshot(token)
            return result

        self.operations.start(State.EXECUTING if message.startswith("/") else State.THINKING, work)

    def update_project_stats(self, project_path: str):
        if not hasattr(self, "proj_files_lbl"):
            return
        if not project_path or project_path == "Niciun proiect selectat":
            self.proj_files_lbl.setText("📄 Fișiere: —")
            self.proj_tests_lbl.setText("🧪 Teste: —")
            self.proj_commit_lbl.setText("🕒 Ultimul commit: —")
            self.proj_branch_lbl.setText("🌿 Branch: —")
            self.proj_act_lbl.setText("Nu există activitate înregistrată.")
        else:
            p = Path(project_path)
            if p.exists() and p.is_dir():
                try:
                    all_files = [
                        f
                        for f in p.rglob("*")
                        if f.is_file()
                        and not any(
                            part.startswith((".", "__pycache__", "venv", ".venv"))
                            for part in f.parts
                        )
                    ]
                    test_files = [
                        f
                        for f in all_files
                        if f.name.startswith("test_") or f.name.endswith("_test.py")
                    ]
                    self.proj_files_lbl.setText(f"📄 Fișiere: {len(all_files):,}")
                    self.proj_tests_lbl.setText(f"🧪 Teste: {len(test_files)}")
                    self.proj_commit_lbl.setText("🕒 Ultimul commit: local")
                    self.proj_branch_lbl.setText("🌿 Branch: main")
                    self.proj_act_lbl.setText(f"Scanat local: {len(all_files)} fișiere identificate.")
                except Exception:
                    self.proj_files_lbl.setText("📄 Fișiere: local")
                    self.proj_tests_lbl.setText("🧪 Teste: —")
                    self.proj_commit_lbl.setText("🕒 Ultimul commit: —")
                    self.proj_branch_lbl.setText("🌿 Branch: —")
                    self.proj_act_lbl.setText("Proiect local activ.")
            else:
                self.proj_files_lbl.setText("📄 Fișiere: —")
                self.proj_tests_lbl.setText("🧪 Teste: —")
                self.proj_commit_lbl.setText("🕒 Ultimul commit: —")
                self.proj_branch_lbl.setText("🌿 Branch: —")
                self.proj_act_lbl.setText("Director inaccesibil.")

    def update_dashboard_tasks(self, tasks_str: str):
        if not hasattr(self, "dashboard_tasks_box"):
            return
        while self.dashboard_tasks_box.count():
            item = self.dashboard_tasks_box.takeAt(0)
            w = item.widget()
            if w and w is not self.dashboard_empty_tasks:
                w.deleteLater()

        lines = [
            line.strip()
            for line in tasks_str.splitlines()
            if line.strip() and not line.startswith("Nu există")
        ]
        active_lines = [l for l in lines if "[ ]" in l]

        if hasattr(self, "tasks_badge_label") and self.tasks_badge_label is not None:
            self.tasks_badge_label.setText(f" {len(active_lines)} ")

        if not lines:
            self.dashboard_empty_tasks.setVisible(True)
            self.dashboard_tasks_box.addWidget(self.dashboard_empty_tasks)
        else:
            self.dashboard_empty_tasks.setVisible(False)
            from jarvis_hybrid.ui.command_center import create_task_row
            for line in lines[:3]:
                done = "[x]" in line
                sub = "Finalizat" if done else "În așteptare"
                pct = 100 if done else 0
                col = "#F3BD38" if done else "#00D9F4"
                card = create_task_row(
                    line, sub, pct=pct, icon_name="Tasks" if not done else "Flask", col=col
                )
                self.dashboard_tasks_box.addWidget(card)

    def update_memory_stats(self):
        db = getattr(self.controller, "db", None)
        if db is None:
            return
        try:
            with db.connect() as conn:
                hist_cnt = conn.execute("SELECT COUNT(*) FROM history").fetchone()[0]
                task_cnt = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                ops_cnt = 0
                try:
                    ops_cnt += conn.execute("SELECT COUNT(*) FROM agent_operations").fetchone()[0]
                except Exception:
                    pass
                try:
                    ops_cnt += conn.execute("SELECT COUNT(*) FROM test_executions").fetchone()[0]
                except Exception:
                    pass
            db_size_kb = 0.0
            p = getattr(db, "path", getattr(db, "db_path", None))
            if p and Path(p).exists():
                db_size_kb = Path(p).stat().st_size / 1024.0

            total = hist_cnt + task_cnt + ops_cnt
            if hasattr(self, "memory_badge_label") and self.memory_badge_label is not None:
                self.memory_badge_label.setText(f" {total} items ")
            if hasattr(self, "mem_conversations_lbl"):
                self.mem_conversations_lbl.setText(f"💬 Mesaje istoric: {hist_cnt}")
            if hasattr(self, "mem_tasks_lbl"):
                self.mem_tasks_lbl.setText(f"📋 Sarcini: {task_cnt}")
            if hasattr(self, "mem_ops_lbl"):
                self.mem_ops_lbl.setText(f"⚡ Operațiuni / Execuții: {ops_cnt}")
            if hasattr(self, "mem_dbsize_lbl"):
                self.mem_dbsize_lbl.setText(f"💾 Dimensiune DB: {db_size_kb:.1f} KB")
        except Exception:
            pass

    def refresh_agents_workspace(self):
        db = getattr(self.controller, "db", None)
        if db is None or not hasattr(self, "agents_history_tabs"):
            return
        try:
            lines = []
            lines.append("=== OPERAȚIUNI REALE ALE AGENȚILOR (AgentOperationStore) ===")
            try:
                from jarvis_hybrid.storage.agent_operation_store import AgentOperationStore
                op_store = AgentOperationStore(db)
                op_store.initialize()
                ops = op_store.list_operations(limit=15)
                if ops:
                    for op in ops:
                        lines.append(
                            f"[{op['created_at'][:19]}] Op: {op['operation_id'][:8]} | Rol: {op['agent_role'].upper()} | Task: {op['task_id'][:8]} | Status: {op['status']}"
                        )
                else:
                    lines.append("Nu există operațiuni de agenți înregistrate în SQLite.")
            except Exception as e:
                lines.append(f"Eroare citire operațiuni: {e}")

            lines.append("\n=== EXECUȚII TESTE IZOLATE (TestExecutionStore) ===")
            try:
                from jarvis_hybrid.storage.test_execution_store import TestExecutionStore
                test_store = TestExecutionStore(db)
                test_store.initialize()
                execs = test_store.list_executions(limit=15)
                if execs:
                    for ex in execs:
                        status_str = ex["final_status"]
                        passed_str = (
                            "PASSED"
                            if ex.get("tests_passed")
                            else (
                                "FAILED"
                                if status_str in ("Failed", "Isolation Failed")
                                else status_str
                            )
                        )
                        lines.append(
                            f"[{str(ex.get('started_at') or ex.get('updated_at'))[:19]}] Ex: {ex['execution_id'][:8]} | Req: {ex['request_id'][:8]} | Fișier: {ex['test_file']} | {passed_str} (exit: {ex.get('exit_code')})"
                        )
                else:
                    lines.append("Nu există execuții de teste înregistrate în SQLite.")
            except Exception as e:
                lines.append(f"Eroare citire execuții teste: {e}")

            self.agents_history_tabs.setPlainText("\n".join(lines))

            if hasattr(self, "agents_active_approval_label"):
                if self.approved_test_request is not None and self.has_valid_test_approval():
                    req = self.approved_test_request
                    self.agents_active_approval_label.setText(
                        f"Cerere aprobată: {req.get('request_id')} | Fișier: {req.get('test_file')} | "
                        f"SHA-256: {str(req.get('sha256'))[:16]}… (Gata pentru execuție manuală)"
                    )
                else:
                    self.agents_active_approval_label.setText("Nicio cerere de aprobare în așteptare.")
        except Exception:
            pass

    def refresh_tasks_workspace(self, tasks_str: str):
        self._raw_tasks = tasks_str
        if hasattr(self, "tasks_view"):
            self.tasks_view.setPlainText(tasks_str)

    def filter_tasks(self, query: str):
        if not hasattr(self, "tasks_view") or not hasattr(self, "_raw_tasks"):
            return
        query = query.strip().casefold()
        if not query:
            self.tasks_view.setPlainText(self._raw_tasks)
            return
        lines = [line for line in self._raw_tasks.splitlines() if query in line.casefold()]
        self.tasks_view.setPlainText("\n".join(lines) if lines else "Nicio sarcină găsită conform filtrului.")

    def set_task_filter(self, mode: str):
        if not hasattr(self, "tasks_view") or not hasattr(self, "_raw_tasks"):
            return
        lines = self._raw_tasks.splitlines()
        if mode == "active":
            filtered = [l for l in lines if "[ ]" in l]
        elif mode == "done":
            filtered = [l for l in lines if "[x]" in l]
        else:
            filtered = lines
        self.tasks_view.setPlainText("\n".join(filtered) if filtered else "Nicio sarcină în această categorie.")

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
            if snapshot.get("opencode"):
                self.on_progress({"opencode": snapshot["opencode"]})
            if "approved_test" in snapshot:
                self.approved_test_request = snapshot["approved_test"]
                if self.approved_test_request is not None and self.test_execution_state is None:
                    self.update_test_execution_status(
                        "Approved",
                        f"ID: {self.approved_test_request['request_id']} (fără execuție)",
                    )
                self.update_controls()
            self.project_label.setText(snapshot["project"])
            self.update_project_stats(snapshot["project"])
            self.tasks_text.setPlainText(snapshot["tasks"])
            self.update_dashboard_tasks(snapshot["tasks"])
            self.update_memory_stats()
            self.refresh_agents_workspace()
            self.refresh_tasks_workspace(snapshot["tasks"])
            self.history_count_label.setText(f'{len(snapshot["history"])} mesaje în ultima citire')
            if not self.history_loaded:
                self.history_loaded = True
                if snapshot["history"]:
                    self.say("ISTORIC", "Ultimele mesaje salvate local")
                    for row in snapshot["history"]:
                        if row.get("thinking"):
                            self.thinking_view.append("RAȚIONAMENT SALVAT:")
                            self.thinking_view.insertPlainText(row["thinking"] + "\n")
                        author = (
                            "Tu"
                            if row["role"] == "user"
                            else f'JARVIS {row.get("model", "")}'
                        )
                        self.say(
                            author,
                            final_text(row["content"])
                            if row["role"] == "assistant"
                            else row["content"],
                        )
        if "text" in result:
            if not (request and self.streamed):
                self.say("JARVIS", result["text"])
            else:
                self.chat.moveCursor(QTextCursor.MoveOperation.End)
                self.chat.insertPlainText("\n\n")
            if request:
                self.generation_status.setText(
                    f"Ready • {time.monotonic() - self.response_started:.1f}s"
                )
        if "model_error" not in result:
            self.status_detail.setText("Operațiune locală finalizată.")

    def update_test_execution_status(self, status, detail=None):
        from jarvis_hybrid.core.test_execution_report import TestExecutionStatus
        resolved = TestExecutionStatus(status).value
        self.test_execution_state = resolved
        if hasattr(self, "test_execution_status"):
            self.test_execution_status.setText(f"Test Sandbox • {resolved}")
        if detail is not None and hasattr(self, "test_execution_detail"):
            self.test_execution_detail.setText(str(detail))

    def on_progress(self, event):
        if "test_execution" in event:
            if self.operations.stopped or self.operations.gate.stopped.is_set():
                return
            data = event["test_execution"]
            if isinstance(data, dict):
                if "approved_request" in data:
                    self.approved_test_request = data["approved_request"]
                elif data.get("status") in (
                    "Preparing",
                    "Running",
                    "Completed",
                    "Failed",
                    "Cancelled",
                    "Isolation Failed",
                ):
                    self.approved_test_request = None
                if "status" in data:
                    self.update_test_execution_status(data["status"], data.get("detail"))
                self.update_controls()
            return
        if "opencode" in event:
            data = event["opencode"]
            server_status = data.get("server_status", {}).get("type")
            detail = " / " + server_status if isinstance(server_status, str) else ""
            if data.get("abort") == "UNCONFIRMED":
                detail += " / ABORT UNCONFIRMED"
            self.opencode_status.setText(
                "OpenCode • " + data["status"] + detail + "\n" + (data.get("session_id") or "Fără sesiune")
            )
            return
        request = event.get("request")
        if (
            not request
            or request != self.active_request
            or self.operations.stopped
            or not self.controller.request_current(request)
        ):
            return
        self.generation_status.setText(event["status"])
        fragment = event.get("text")
        if fragment:
            channel = event["channel"]
            if channel == "thinking":
                self.thinking_view.moveCursor(QTextCursor.MoveOperation.End)
                self.thinking_view.insertPlainText(fragment)
                return
            if self.globe.state != State.STOPPED:
                self.globe.set_state(State.RESPONDING)
                self.status.setText(State.RESPONDING.value)
                for name, item in self.state_labels.items():
                    item.setProperty("active", name == State.RESPONDING.value)
                    item.style().unpolish(item)
                    item.style().polish(item)
                    item.update()
            self.chat.moveCursor(QTextCursor.MoveOperation.End)
            if not self.streamed:
                self.chat.insertPlainText(f"JARVIS [{request.mode.value} / {request.model}]:\n")
            self.chat.insertPlainText(fragment)
            self.chat.ensureCursorVisible()
            self.streamed = True
            self.stream_channel = channel

    def on_error(self, message):
        self.generation_status.setText("Error")
        if self.streamed:
            self.say("SYSTEM", "Răspuns incomplet — nu a fost salvat ca răspuns final.")
        self.say("EROARE", message)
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
        if hasattr(self, "execute_approved_button"):
            self.execute_approved_button.setEnabled(available and self.has_valid_test_approval())
        self.reset_button.setEnabled(self.operations.stopped and self.worker is None)
        if self.operations.stopped:
            pending = (
                " Workerul încă se încheie; rezultatul va fi ignorat."
                if self.worker
                else " Poți reseta operațiunile."
            )
            self.status_detail.setText("STOPPED — operațiuni noi blocate." + pending)
        if available:
            self.entry.setFocus()

    def show_approval(self, request):
        if (
            self.closed
            or self.operations.stopped
            or self.operations.gate.stopped.is_set()
            or self.approval_box is not None
            or request.ready.is_set()
            or (
                request.operation_id is not None
                and request.operation_id != self.operations.operation_id
            )
        ):
            request.answer(False)
            return
        text = f"{request.action.kind}\n{request.action.target}"
        if request.action.kind == "tests.approve":
            from jarvis_hybrid.core.test_approval_service import TestReview
            review = request.action.details
            if (
                not isinstance(review, TestReview)
                or review.request_id != request.action.target
                or request.operation_id != self.operations.operation_id
                or self.worker is None
                or self.operations.token is None
                or self.operations.token.event.is_set()
            ):
                request.answer(False)
                return
            text = (
                f"Cerere de aprobare teste (fără execuție)\n\n"
                f"ID: {review.request_id}\nFișier: {review.test_file}\n"
                f"Comandă: {review.command}\nDirector de lucru: {review.workspace}\n"
                f"SHA-256: {review.sha256}\nExpirare (UTC): {review.expires_utc}\n\n"
                "Da înregistrează numai aprobarea. Nu pornește teste. SHA-256 nu este sandbox."
            )
        elif request.action.kind == "tests.execute_approved":
            from jarvis_hybrid.core.test_approval_service import (
                ApprovedExecutionDetails,
                verify_execution_ticket_active,
            )
            details = request.action.details
            if (
                not isinstance(details, ApprovedExecutionDetails)
                or details.request_id != request.action.target
                or request.operation_id != self.operations.operation_id
                or self.worker is None
                or self.operations.token is None
                or self.operations.token.event.is_set()
            ):
                request.answer(False)
                return
            try:
                verify_execution_ticket_active(
                    details.ticket,
                    gate=self.operations.gate,
                    token=self.operations.token,
                )
            except Exception:
                request.answer(False)
                return
            lim = details.limits
            ram_mb = getattr(lim, "memory_bytes", 256 * 1024 * 1024) // (1024 * 1024)
            cpu_pct = getattr(lim, "cpu_percent", 25)
            wall_s = getattr(lim, "wall_seconds", 15)
            procs = getattr(lim, "active_processes", 1)
            tmp_mb = getattr(lim, "max_tmp_bytes", 32 * 1024 * 1024) // (1024 * 1024)
            text = (
                f"Confirmare execuție test aprobat în WindowsTestSandbox\n\n"
                f"Request ID: {details.request_id}\n"
                f"Fișier: {details.test_file}\n"
                f"Workspace: {details.workspace}\n"
                f"Comandă: {details.command}\n"
                f"SHA-256: {details.sha256}\n"
                f"Limite sandbox: CPU {cpu_pct}% | RAM {ram_mb} MiB | Timp {wall_s}s | "
                f"Procese {procs} | Spațiu tmp {tmp_mb} MiB\n\n"
                "Da lansează testul în AppContainer (fără capabilități) + Job Object din directorul izolat de staging."
            )
        box = QMessageBox(self)
        box.setWindowTitle("Security Gate / Confirmare")
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText(text)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setEscapeButton(QMessageBox.StandardButton.No)
        box.setWindowModality(Qt.WindowModality.NonModal)
        self.approval_box, self.approval_request = box, request

        def answered(result):
            current = self.approval_request is request and self.approval_box is box
            request.answer(
                current
                and result == QMessageBox.StandardButton.Yes
                and not self.closed
                and not self.operations.stopped
                and not self.operations.gate.stopped.is_set()
                and (
                    request.operation_id is None
                    or request.operation_id == self.operations.operation_id
                )
                and not (self.operations.token and self.operations.token.event.is_set())
            )
            if current:
                self.approval_box = self.approval_request = None
            box.deleteLater()

        box.finished.connect(answered)
        box.show()

    def emergency_stop(self):
        self.approved_test_request = None
        if self.test_execution_state in ("Pending Approval", "Approved", "Preparing", "Running"):
            db = getattr(self.controller, "db", None)
            if db is not None:
                try:
                    from jarvis_hybrid.storage.test_execution_store import TestExecutionStore
                    store = TestExecutionStore(db)
                    store.initialize()
                    store.cancel_active_executions("Emergency Stop activ.")
                except Exception:
                    pass
        self.update_test_execution_status("Cancelled", "Anulat prin Emergency Stop.")
        self.operations.stop()
        bridge = getattr(self.controller, "opencode", None)
        if bridge and bridge.state.get("status") == "RUNNING":
            self.opencode_status.setText("OpenCode • ANULARE SOLICITATĂ\n" + (bridge.session_id or ""))
        if self.streamed:
            self.say("SYSTEM", "Răspuns anulat și incomplet — nu a fost salvat ca răspuns final.")
        self.generation_status.setText("Stopped")
        if self.approval_box:
            self.approval_box.reject()
        self.say(
            "SYSTEM",
            "Emergency Stop activ. Rezultatele întârziate sunt ignorate. Aplicațiile deja deschise rămân deschise.",
        )

    def reset_operations(self):
        if self.operations.reset():
            self.status_detail.setText("Resetare explicită efectuată. Operațiunile locale sunt disponibile.")
            self.load_snapshot()

    def update_monitor(self):
        try:
            data = self.monitor.sample()
            self.cpu_label.setText(
                "CPU  — prima măsurare" if data["cpu"] is None else f'CPU  {data["cpu"]:.1f}%'
            )
            self.cpu_bar.setValue(round(data["cpu"] or 0))
            self.ram_label.setText(f'RAM  {data["ram"]:.1f}%')
            self.ram_bar.setValue(round(data["ram"]))
            self.memory_label.setText(f'{data["used_gb"]:.1f} / {data["total_gb"]:.1f} GB utilizați')
            import psutil
            try:
                disk_val = psutil.disk_usage(".").percent
            except Exception:
                disk_val = None
            if hasattr(self, "gauge_widget"):
                self.gauge_widget.set_values(data.get("cpu"), data.get("ram"), disk=disk_val, gpu=None)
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
