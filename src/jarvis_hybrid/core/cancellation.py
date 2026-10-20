"""Cooperative cancellation. Completed effects are never rolled back implicitly."""
from threading import Event


class CancelledError(Exception):
    pass


class CancellationToken:
    def __init__(self):
        self.event = Event()
        self.publish = lambda value: None

    def cancel(self):
        self.event.set()

    def check(self):
        if self.event.is_set():
            raise CancelledError("Operațiune anulată.")
