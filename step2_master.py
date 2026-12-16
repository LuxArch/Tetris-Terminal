"""Step 2 spike master: launch one borderless console window, print the three
measurements, and move it smoothly with the arrow keys (cross-process SetWindowPos).

Run:  python step2_master.py
Keys: arrow keys = move the window, Q = quit.
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT = os.path.join(HERE, "step2_child_report.txt")
TITLE = "STEP2-SPIKE"

# --- tunables ---
MOVE_STEP = 8      # pixels moved per frame while a key is held
FRAME_DT = 0.016   # ~60 fps

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                            ctypes.c_int, ctypes.c_int, ctypes.c_uint]
u32.SetWindowPos.restype = wt.BOOL
u32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
u32.GetAsyncKeyState.restype = ctypes.c_short

VK = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28}
VK_Q = 0x51
SWP_NOSIZE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0004, 0x0010


def down(vk):
    return bool(u32.GetAsyncKeyState(vk) & 0x8000)


def wait_ready(timeout=15.0):
    """Wait until the child finishes setup (report contains READY)."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(REPORT):
            try:
                txt = open(REPORT, encoding="utf-8", errors="replace").read()
            except OSError:
                txt = ""
            if "READY" in txt:
                return txt
        time.sleep(0.1)
    return open(REPORT, encoding="utf-8", errors="replace").read() if os.path.exists(REPORT) else ""


def parse(report):
    vals = {}
    for line in report.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            vals[k.strip()] = v.strip()
    return vals


def main():
    # fresh report each run
    if os.path.exists(REPORT):
        os.remove(REPORT)

    proc = subprocess.Popen(
        ["conhost.exe", sys.executable, os.path.join(HERE, "step2_child.py")],
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )
    report = wait_ready()
    vals = parse(report)

    hwnd = u32.FindWindowW(None, TITLE)
    if not hwnd:
        print("master: could not find the child window")
        proc.terminate()
        return

    print("=" * 60)
    print("STEP 2 SPIKE — measurements")
    print("=" * 60)
    print(f"  character cell size      : {vals.get('CELL', '?')} px")
    print(f"  minimum window size      : {vals.get('MIN_WINDOW', '?')} px (no enforced minimum)")
    dg = vals.get("DWM_GAP", "?")
    print(f"  GetWindowRect vs DWM gap : L,T,R,B = {dg}  (0 = frameless, exact)")
    print(f"  exact cols x rows match  : {'YES' if vals.get('EXACT') == '1' else 'NO'}")
    print("=" * 60)
    print("  Arrow keys = move the window    Q = quit")
    print("=" * 60)

    child_pid = int(vals.get("CHILD_PID", "0") or 0)
    print(f"  [debug] conhost pid={proc.pid}  child pid={child_pid}")

    r = wt.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    x, y = r.left, r.top

    # optional non-interactive run for verification: --selftest <seconds>
    selftest = None
    if "--selftest" in sys.argv:
        selftest = float(sys.argv[sys.argv.index("--selftest") + 1])

    start = time.time()
    try:
        while True:
            if down(VK_Q):
                break
            if selftest is not None and time.time() - start > selftest:
                break
            dx = dy = 0
            if down(VK["left"]):  dx -= MOVE_STEP
            if down(VK["right"]): dx += MOVE_STEP
            if down(VK["up"]):    dy -= MOVE_STEP
            if down(VK["down"]):  dy += MOVE_STEP
            if dx or dy:
                x += dx
                y += dy
                u32.SetWindowPos(hwnd, 0, x, y, 0, 0,
                                 SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
            time.sleep(FRAME_DT)
    except KeyboardInterrupt:
        pass
    finally:
        # targeted cleanup only — never kill by image name (would hit the user's shell)
        if child_pid:
            subprocess.run(["taskkill", "/F", "/PID", str(child_pid)],
                          capture_output=True)
        if proc.poll() is None:
            proc.terminate()


if __name__ == "__main__":
    main()