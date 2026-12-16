"""Probe 3 master: launch probe3_child.py in a classic conhost window, verify, wait."""
import ctypes
import subprocess
import sys
import time

u32 = ctypes.windll.user32


def main():
    p = subprocess.Popen(
        ["conhost.exe", sys.executable, "probe3_child.py"],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    deadline = time.time() + 10
    hwnd = 0
    while time.time() < deadline:
        hwnd = u32.FindWindowW(None, "SPIKE-P3")
        if hwnd:
            break
        time.sleep(0.1)
    print(f"master: conhost pid={p.pid} FindWindowW('SPIKE-P3') -> {hwnd}")
    time.sleep(25)
    print(f"master: child exit code = {p.poll()}")
    p.terminate()


if __name__ == "__main__":
    main()