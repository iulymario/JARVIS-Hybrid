"""Non-blocking psutil samples; first CPU measurement is deliberately unavailable."""
import psutil


class SystemMonitor:
    def __init__(self):
        self.primed = False

    def sample(self):
        cpu = psutil.cpu_percent(interval=None)
        memory = psutil.virtual_memory()
        result = {"cpu": cpu if self.primed else None,
                  "ram": memory.percent, "used_gb": memory.used / 1024**3,
                  "total_gb": memory.total / 1024**3}
        self.primed = True
        return result
