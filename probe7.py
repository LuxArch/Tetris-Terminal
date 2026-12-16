"""Probe 7 master. Short-lived child; only terminates the conhost it spawned (by PID)."""
import ctypes
import subprocess
import sys
import time

u32 = ctypes.windll.user32


def main():
    p = subprocess.Popen(
        ["conhost.exe", sys.executable, "probe7_child.py"],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    deadline = time.time() + 10
    hwnd = 0
    while time.time() < deadline:
        hwnd = u32.FindWindowW(None, "SPIKE-P7")
        if hwnd:
            break
        time.sleep(0.1)
    print(f"master: conhost pid={p.pid} FindWindowW('SPIKE-P7') -> {hwnd}")
    time.sleep(14)  # let child finish its work and exit on its own
    print(f"master: conhost exit = {p.poll()}")
    if p.poll() is None:
        p.terminate()  # targeted: only this conhost, by PID


if __name__ == "__main__":
    main()