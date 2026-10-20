"""Deny-by-default policy skeleton, not an operating-system sandbox."""

from dataclasses import dataclass
from threading import Event


@dataclass(frozen=True)
class Action:
    kind: str
    target: str


class SecurityGate:
    def __init__(self):
        self.stopped = Event()

    def stop(self):
        self.stopped.set()

    def reset(self):
        self.stopped.clear()

    READ_ACTIONS = frozenset({"project.scan", "tasks.read"})
    CONFIRMED_ACTIONS = frozenset({
        "app.notepad", "app.calculator", "app.paint", "app.explorer",
        "app.project", "app.vscode", "project.select",
    })
    LOCAL_ACTIONS = frozenset({"tasks.add", "tasks.done", "chat.local"})

    def authorize(self, action: Action, confirm=None):
        if self.stopped.is_set():
            raise PermissionError("Emergency Stop activ.")
        if action.kind in self.READ_ACTIONS | self.LOCAL_ACTIONS:
            return
        if action.kind in self.CONFIRMED_ACTIONS and confirm is not None:
            if confirm(action) is True and not self.stopped.is_set():
                return
        raise PermissionError(f"Acțiune refuzată: {action.kind}")
