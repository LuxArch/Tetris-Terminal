"""Region-clip probe master.

Launches the child in its own classic console window, waits for the probe to
finish, prints the report, then lets you move the (clipped) window with the
arrow keys to confirm the region survives movement. Q quits.
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "region_child.py")
REPORT = os.path.join(HERE, "region_report.txt")
TITLE = "REGION-PROBE"

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
u32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u32.GetWindowRect.restype = wt.BOOL
u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = wt.SHORT

MOVE_STEP = 8
FRAME_DT = 0.016
VK = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}
VK_Q = 0x51

def down(vk):
    return bool(u32.GetAsyncKeyState(vk) & 0x8000)

def wait_ready(timeout=20.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if os.path.exists(REPORT):
            txt = open(REPORT, encoding="utf-8", errors="replace").read()
            if "READY" in txt:
                return txt
        time.sleep(0.1)
    return open(REPORT, encoding="utf-8", errors="replace").read() if os.path.exists(REPORT) else ""

def main():
    selftest = "--selftest" in sys.argv
    if os.path.exists(REPORT):
        os.remove(REPORT)
    proc = subprocess.Popen(["conhost.exe", sys.executable, CHILD],
                            creationflags=subprocess.CREATE_NEW_CONSOLE)
    txt = wait_ready()
    hwnd = u32.FindWindowW(None, TITLE)
    print("=== REGION PROBE REPORT ===")
    print(txt if txt else "(no report)")
    print("=== end report ===")
    if not hwnd:
        print("could not find child window"); return
    print("child window found; arrow keys move it, Q quits")
    if selftest:
        print("[selftest] skipping interactive loop")
        _cleanup(txt, proc)
        return
    r = wt.RECT(); u32.GetWindowRect(hwnd, ctypes.byref(r))
    x, y = r.left, r.top
    while True:
        moved = False
        if down(VK["left"]):  x -= MOVE_STEP; moved = True
        if down(VK["right"]): x += MOVE_STEP; moved = True
        if down(VK["up"]):    y -= MOVE_STEP; moved = True
        if down(VK["down"]):  y += MOVE_STEP; moved = True
        if moved:
            u32.SetWindowPos(hwnd, 0, x, y, 0, 0, 0x0001|0x0004|0x0010)
        if down(VK_Q):
            break
        time.sleep(FRAME_DT)
    # cleanup by specific PIDs only
    child_pid = 0
    for line in txt.splitlines():
        if line.startswith("CHILD_PID="):
            try: child_pid = int(line.split("=", 1)[1].strip())
            except ValueError: pass
    if child_pid:
        subprocess.run(["taskkill", "/F", "/PID", str(child_pid)], capture_output=True)
    if proc.poll() is None:
        proc.terminate()

def _cleanup(txt, proc):
    child_pid = 0
    for line in txt.splitlines():
        if line.startswith("CHILD_PID="):
            try: child_pid = int(line.split("=", 1)[1].strip())
            except ValueError: pass
    if child_pid:
        subprocess.run(["taskkill", "/F", "/PID", str(child_pid)], capture_output=True)
    if proc.poll() is None:
        proc.terminate()

if __name__ == "__main__":
    main()