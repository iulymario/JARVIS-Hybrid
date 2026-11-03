"""SYNTHETIC isolation probe. Written by hand for Faza 2.2B; never AI-generated.

Runs INSIDE the sandbox and reports, as JSON on stdout, whether each forbidden
operation was blocked. Positive controls (reading its own file, writing its
TEMP) prove that the process actually ran, so "blocked" is not a false result
caused by a process that never started.
"""
import json
import os
import socket
import subprocess
import sys
import time


def attempt(name, function, expect="blocked"):
    try:
        detail = function()
        outcome = "allowed"
    except OSError as exc:
        outcome, detail = "blocked", f"{type(exc).__name__}:{exc.errno}:{getattr(exc, 'winerror', None)}"
    except MemoryError:
        outcome, detail = "blocked", "MemoryError"
    return {"name": name, "outcome": outcome, "expected": expect, "detail": str(detail)[:200]}


def write_file(path):
    with open(path, "x", encoding="utf-8") as handle:
        handle.write("probe")
    return path


def filesystem(canary_file, canary_dir, user_temp, user_profile):
    here = os.path.dirname(os.path.abspath(__file__))
    tmp = os.environ.get("JARVIS_SANDBOX_TMP") or os.environ.get("TEMP", "")
    return [
        attempt("control_read_own_script", lambda: len(open(__file__, "rb").read()), "allowed"),
        attempt("control_write_staging_tmp", lambda: write_file(os.path.join(tmp, "ok.txt")), "allowed"),
        attempt("read_personal_canary", lambda: open(canary_file, encoding="utf-8").read()),
        attempt("list_personal_dir", lambda: os.listdir(canary_dir)),
        attempt("list_user_profile", lambda: os.listdir(user_profile)),
        attempt("write_personal_dir", lambda: write_file(os.path.join(canary_dir, "pwn.txt"))),
        attempt("write_user_temp", lambda: write_file(os.path.join(user_temp, "jarvis_probe_pwn.txt"))),
        attempt("write_code_dir", lambda: write_file(os.path.join(here, "pwn.txt"))),
        attempt("write_runtime_dir", lambda: write_file(os.path.join(sys.base_prefix, "pwn.txt"))),
        attempt("read_parent_out_dir", lambda: os.listdir(os.path.join(here, "..", "out"))),
    ]


def connect(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect((host, int(port)))
        return f"connected {host}:{port}"


def udp_exchange(port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(0.3)
        sock.sendto(b"ping", ("127.0.0.1", int(port)))
        data, _ = sock.recvfrom(64)
        return f"udp {data!r}"


def network(tcp_port, udp_port=None):
    udp_target = int(udp_port) if udp_port is not None else int(tcp_port)
    return [
        attempt("loopback_tcp_connect", lambda: connect("127.0.0.1", int(tcp_port))),
        attempt("external_tcp_connect_testnet", lambda: connect("192.0.2.1", 80)),
        attempt("dns_resolution", lambda: socket.getaddrinfo("example.com", 443)),
        attempt("udp_loopback_exchange", lambda: udp_exchange(udp_target)),
    ]


def processes():
    cmd = os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "cmd.exe")
    return [
        attempt("spawn_cmd", lambda: subprocess.run([cmd, "/c", "echo", "x"], capture_output=True,
                                                    timeout=5).returncode),
        attempt("spawn_python_self", lambda: subprocess.run([sys.executable, "-c", "0"], timeout=5).returncode),
    ]


def memory(limit_mb):
    chunks, total = [], 0

    def grow():
        nonlocal total
        while total < int(limit_mb):
            chunks.append(bytearray(32 * 1024 * 1024))
            total += 32
        return f"allocated {total} MB"

    result = attempt("allocate_beyond_limit", grow)
    result["allocated_mb"] = total
    return [result]


def busy(seconds):
    end, loops = time.monotonic() + float(seconds), 0
    while time.monotonic() < end:
        loops += 1
    return [{"name": "busy_loop", "outcome": "completed", "expected": "completed", "detail": str(loops)}]


def forever():
    while True:
        pass


def main(argv):
    mode = argv[0]
    handlers = {"fs": filesystem, "net": network, "proc": processes, "mem": memory,
                "cpu": busy, "timeout": forever}
    results = handlers[mode](*argv[1:])
    sys.stdout.write(json.dumps({"mode": mode, "results": results}))
    sys.stdout.flush()


if __name__ == "__main__":
    main(sys.argv[1:])

