"""Workers use a mailbox, not Qt objects; late results cannot touch a closed UI."""
from dataclasses import dataclass, field
from enum import Enum
import queue
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from jarvis_hybrid.core.cancellation import CancellationToken, CancelledError


class State(str, Enum):
    IDLE = "IDLE"
    THINKING = "THINKING"
    RESPONDING = "RESPONDING"
    EXECUTING = "EXECUTING"
    ERROR = "ERROR"
    STOPPED = "STOPPED"


@dataclass
class Approval:
    action: object
    ready: threading.Event = field(default_factory=threading.Event)
    accepted: bool = False
    operation_id: int | None = None
    _answer_lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def answer(self, accepted):
        with self._answer_lock:
            if not self.ready.is_set():
                self.accepted = accepted is True
                self.ready.set()


class Operations(QObject):
    state_changed = Signal(object)
    result = Signal(object)
    failed = Signal(str)
    approval = Signal(object)
    availability = Signal()
    progress = Signal(object)

    def __init__(self, gate, parent=None):
        super().__init__(parent)
        self.gate = gate
        self.state = State.IDLE
        self.stopped = False
        self.worker = None
        self.token = None
        self.mailbox = queue.Queue()
        self.operation_id = 0
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def set_state(self, state):
        if self.state != state:
            self.state = state
            self.state_changed.emit(state)

    def start(self, state, function):
        if self.stopped or self.worker is not None:
            return False
        token = self.token = CancellationToken()
        mailbox = self.mailbox
        self.operation_id += 1
        operation_id = self.operation_id
        token.publish = lambda value: mailbox.put(("progress", (operation_id, value)))

        def confirm(action):
            token.check()
            request = Approval(action, operation_id=operation_id)
            mailbox.put(("approval", request))
            while not request.ready.wait(0.05):
                token.check()
            token.check()
            return request.accepted

        def run():
            try:
                result = function(token, confirm)
                token.check()
                mailbox.put(("result", result))
            except CancelledError:
                pass
            except Exception as exc:
                mailbox.put(("error", str(exc)))
            finally:
                mailbox.put(("done", None))

        self.worker = threading.Thread(target=run, daemon=True, name="jarvis-operation")
        self.set_state(state)
        self.availability.emit()
        self.worker.start()
        return True

    def poll(self):
        while True:
            try:
                kind, value = self.mailbox.get_nowait()
            except queue.Empty:
                break
            if kind == "done":
                self.worker = None
                if not self.stopped and self.state != State.ERROR:
                    self.set_state(State.IDLE)
                self.availability.emit()
            elif self.stopped or (self.token and self.token.event.is_set()):
                if kind == "approval":
                    value.answer(False)
                elif kind == "progress":
                    operation_id, payload = value
                    if (operation_id == self.operation_id
                            and isinstance(payload, dict)
                            and isinstance(payload.get("opencode"), dict)
                            and payload["opencode"].get("status") != "RUNNING"):
                        self.progress.emit({"opencode": payload["opencode"]})
            elif kind == "approval":
                self.approval.emit(value)
            elif kind == "progress":
                operation_id, payload = value
                if operation_id == self.operation_id and self.worker is not None:
                    self.progress.emit(payload)
            elif kind == "result":
                self.result.emit(value)
            elif kind == "error":
                self.set_state(State.ERROR)
                self.failed.emit(value)

    def stop(self):
        self.stopped = True
        self.gate.stop()
        if self.token:
            self.token.cancel()
        self.set_state(State.STOPPED)
        self.availability.emit()

    def reset(self):
        # Bound concurrency: do not pile up abandoned HTTP requests.
        if self.worker is not None:
            return False
        self.stopped = False
        self.gate.reset()
        self.set_state(State.IDLE)
        self.availability.emit()
        return True

    def close(self):
        self.stop()
        self.timer.stop()
