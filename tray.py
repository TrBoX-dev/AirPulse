import ctypes, subprocess, sys, os
from ctypes import wintypes as w
import common
import power

user32, shell32, kernel32 = ctypes.windll.user32, ctypes.windll.shell32, ctypes.windll.kernel32
PROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("proc", PROC), ("cls", ctypes.c_int), ("wnd", ctypes.c_int),
                ("instance", w.HINSTANCE), ("icon", w.HICON), ("cursor", w.HANDLE),
                ("brush", w.HBRUSH), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]


class NOTIFY(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("id", w.UINT), ("flags", w.UINT),
                ("message", w.UINT), ("icon", w.HICON), ("tip", w.WCHAR * 128),
                ("state", w.DWORD), ("mask", w.DWORD), ("info", w.WCHAR * 256), ("version", w.UINT),
                ("title", w.WCHAR * 64), ("info_flags", w.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", w.HICON)]


user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = ctypes.c_ssize_t
user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
user32.CreateWindowExW.restype = w.HWND
user32.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT]
user32.LoadImageW.restype = w.HANDLE
user32.CreatePopupMenu.restype = w.HMENU
user32.AppendMenuW.argtypes = [w.HMENU, w.UINT, ctypes.c_size_t, w.LPCWSTR]
user32.TrackPopupMenu.argtypes = [w.HMENU, w.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID]
user32.DestroyMenu.argtypes = [w.HMENU]
user32.SetForegroundWindow.argtypes = [w.HWND]
kernel32.GetModuleHandleW.restype = w.HMODULE

BARS = [("Music", "music"), ("CPU usage", "cpu"), ("RAM usage", "ram"), ("Volume", "volume"), ("Off", "off")]


def open_window():
    subprocess.Popen([sys.executable, os.path.join(common.HERE, "app.pyw")])


current = None


def notify(text):
    if current:
        current.flags, current.title, current.info = 0x17, "AirPulse", text
        shell32.Shell_NotifyIconW(1, ctypes.byref(current))
        current.flags = 7


def run(stop):
    """Tray icon with its own message loop. `stop` is set when the user chooses Exit."""
    taskbar = user32.RegisterWindowMessageW("TaskbarCreated")
    global current
    data = current = NOTIFY()

    def menu(hwnd):
        s, m = common.load(), user32.CreatePopupMenu()
        user32.AppendMenuW(m, 0, 1, "Open AirPulse")
        user32.AppendMenuW(m, 0x800, 0, None)
        for i, (text, key) in enumerate(BARS):
            user32.AppendMenuW(m, 8 if s["bar"] == key else 0, 10 + i, "Bar: " + text)
        user32.AppendMenuW(m, 8 if s["screen"] else 0, 2, "Screen on")
        user32.AppendMenuW(m, 0x800, 0, None)
        user32.AppendMenuW(m, 0, 4, "Cancel shutdown")
        user32.AppendMenuW(m, 0, 3, "Exit")
        point = w.POINT()
        user32.GetCursorPos(ctypes.byref(point))
        user32.SetForegroundWindow(hwnd)
        choice = user32.TrackPopupMenu(m, 0x100, point.x, point.y, 0, hwnd, None)
        user32.DestroyMenu(m)
        if choice == 1:
            open_window()
        elif choice == 4:
            power.cancel()
        elif choice == 3:
            shell32.Shell_NotifyIconW(2, ctypes.byref(data))
            stop.set()
            user32.PostQuitMessage(0)
        elif choice:
            s = common.load()
            if choice == 2:
                s["screen"] = not s["screen"]
            else:
                s["bar"] = BARS[choice - 10][1]
            common.save(s)

    def proc(hwnd, message, wp, lp):
        if message == 0x8001 and lp == 0x202:      # left click
            open_window()
        elif message == 0x8001 and lp == 0x205:    # right click
            menu(hwnd)
        elif message == taskbar:                   # Explorer (re)started
            shell32.Shell_NotifyIconW(0, ctypes.byref(data))
        return user32.DefWindowProcW(hwnd, message, wp, lp)

    cls = WNDCLASS(proc=PROC(proc), instance=kernel32.GetModuleHandleW(None), name="AirPulseTray")
    user32.RegisterClassW(ctypes.byref(cls))
    hwnd = user32.CreateWindowExW(0, cls.name, "AirPulse", 0, 0, 0, 0, 0, None, None, cls.instance, None)
    data.size, data.hwnd, data.id, data.flags = ctypes.sizeof(data), hwnd, 1, 7
    data.message, data.tip = 0x8001, "AirPulse"
    data.icon = user32.LoadImageW(None, common.ICON, 1, 32, 32, 0x10)
    shell32.Shell_NotifyIconW(0, ctypes.byref(data))
    msg = w.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
