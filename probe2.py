"""Probe 2: which launch method gives a CLASSIC conhost window (ConsoleWindowClass)?

  A: Popen(["conhost.exe", <cmd>...], CREATE_NEW_CONSOLE)
  B: Popen(["conhost.exe"], CREATE_NEW_CONSOLE)            (bare)
  C: child launched with CREATE_NO_WINDOW, calls AllocConsole() itself
"""
import ctypes
import ctypes.wintypes as wt
import subprocess
import sys
import time

u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32


def report(tag, p, title, wait=4.0):
    deadline = time.time() + wait
    hwnd = 0
    while time.time() < deadline:
        hwnd = u32.FindWindowW(None, title)
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        print(f"{tag}: no window with title {title!r}")
        return None
    buf = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, buf, 256)
    r = wt.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    print(f"{tag}: hwnd={hwnd} class={buf.value!r} rect={r.right-r.left}x{r.bottom-r.top}")
    return hwnd


def main():
    # --- A: conhost.exe with command line args ---
    title_a = "SPIKE-A"
    cmd_a = f"import ctypes,time; ctypes.windll.kernel32.SetConsoleTitleW('{title_a}'); time.sleep(30)"
    pa = subprocess.Popen(["conhost.exe", sys.executable, "-c", cmd_a],
                          creationflags=subprocess.CREATE_NEW_CONSOLE)
    ha = report("A (conhost.exe <cmd>)", pa, title_a)

    # --- B: bare conhost.exe, then set title from outside? bare opens interactive console.
    # Instead: conhost.exe running cmd that sets title
    title_b = "SPIKE-B"
    cmd_b = f'python -c "import ctypes,time; ctypes.windll.kernel32.SetConsoleTitleW(\'{title_b}\'); time.sleep(30)"'
    pb = subprocess.Popen(["conhost.exe", cmd_b],
                          creationflags=subprocess.CREATE_NEW_CONSOLE)
    hb = report("B (conhost.exe <string>)", pb, title_b)

    # --- C: child with no window, AllocConsole() itself ---
    title_c = "SPIKE-C"
    child_c = f'''
import ctypes, sys, time
k32 = ctypes.windll.kernel32
u32 = ctypes.windll.user32
if not k32.AllocConsole():
    print("AllocConsole failed", k32.GetLastError())
    sys.exit(1)
hwnd = u32.GetConsoleWindow()
k32.SetConsoleTitleW("{title_c}")
time.sleep(0.5)
hwnd = u32.FindWindowW(None, "{title_c}")
buf = ctypes.create_unicode_buffer(256)
u32.GetClassNameW(hwnd or u32.GetConsoleWindow(), buf, 256)
# write a line through the new console via WriteConsoleW
h = k32.GetStdHandle(-10)
written = wt.DWORD()
ctypes.windll.kernel32.WriteConsoleW(h, "child C alive\\n", 13, ctypes.byref(written), None)
print("C: console hwnd class =", buf.value)
time.sleep(30)
'''
    pc = subprocess.Popen([sys.executable, "-c", child_c],
                          creationflags=subprocess.CREATE_NO_WINDOW,
                          stdout=subprocess.PIPE)
    hc = report("C (AllocConsole in child)", pc, title_c)
    line = pc.stdout.readline()
    print("C child stdout:", line.decode("latin-1").strip())

    for tag, p in (("A", pa), ("B", pb), ("C", pc)):
        p.terminate()
    time.sleep(1)


if __name__ == "__main__":
    main()