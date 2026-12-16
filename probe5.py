"""Probe 5 master."""
import ctypes
import subprocess
import sys
import time

u32 = ctypes.windll.user32


def main():
    p = subprocess.Popen(
        ["conhost.exe", sys.executable, "probe5_child.py"],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    deadline = time.time() + 10
    hwnd = 0
    while time.time() < deadline:
        hwnd = u32.FindWindowW(None, "SPIKE-P5")
        if hwnd:
            break
        time.sleep(0.1)
    print(f"master: conhost pid={p.pid} FindWindowW('SPIKE-P5') -> {hwnd}")
    time.sleep(30)
    print(f"master: conhost exit = {p.poll()}")
    p.terminate()


if __name__ == "__main__":
    main()