"""Reads the Steam / Epic window. Screenshots stay in RAM only."""
import asyncio, ctypes, os, re, time
from ctypes import wintypes as w

import psutil
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter
import winrt.windows.foundation, winrt.windows.foundation.collections

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.SetProcessDPIAware()
for f in (user32.GetDC, gdi32.CreateCompatibleDC, gdi32.CreateCompatibleBitmap, gdi32.SelectObject):
    f.restype = ctypes.c_void_p
user32.GetDC.argtypes = [w.HWND]
user32.ReleaseDC.argtypes = [w.HWND, ctypes.c_void_p]
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.DeleteObject.argtypes = gdi32.DeleteDC.argtypes = [ctypes.c_void_p]
user32.PrintWindow.argtypes = [w.HWND, ctypes.c_void_p, w.UINT]
gdi32.GetDIBits.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.UINT, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.UINT]

APPS = {"steamwebhelper.exe": "Steam", "steam.exe": "Steam", "epicgameslauncher.exe": "Epic"}


def windows():
    """Largest visible window of each store: {name: (hwnd, width, height, minimised)}."""
    found = {}
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            pid, rect = w.DWORD(), w.RECT()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            try:
                name = APPS.get(psutil.Process(pid.value).name().lower())
            except psutil.Error:
                name = None
            if name:
                minimised = bool(user32.IsIconic(hwnd))
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                width, height = rect.right - rect.left, rect.bottom - rect.top
                if (minimised or width > 400) and (name not in found or width * height > found[name][1] * found[name][2]):
                    found[name] = (hwnd, width, height, minimised)
        return True
    user32.EnumWindows(ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)(each), 0)
    return found


def capture(hwnd, width, height):
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
    old = gdi32.SelectObject(memory, bitmap)
    user32.PrintWindow(hwnd, memory, 2)          # 2 = full content, even if covered
    gdi32.SelectObject(memory, old)
    header = ctypes.create_string_buffer(44)
    ctypes.memmove(header, bytes(ctypes.c_uint32(40)) + bytes(ctypes.c_int32(width)) + bytes(ctypes.c_int32(-height))
                   + bytes(ctypes.c_uint16(1)) + bytes(ctypes.c_uint16(32)), 16)
    pixels = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(memory, bitmap, 0, height, pixels, header, 0)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)
    return pixels.raw


async def read(engine, pixels, width, height):
    writer = DataWriter()
    writer.write_bytes(pixels)
    image = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.BGRA8, width, height)
    result = await engine.recognize_async(image)
    return [line.text for line in result.lines]


def parse(lines):
    """(percent or None, downloaded GB or None) from the Downloads page, or None if this is not it."""
    if not any(re.search(r"bps|[GM]B/s", t, re.I) for t in lines):
        return None                      # no speed shown: not an active download page
    percent = gb = None
    for line in lines:
        match = re.fullmatch(r"\s*(\d{1,3})\s?%\s*", line)
        if match and int(match.group(1)) <= 100:
            percent = int(match.group(1))
        match = re.search(r"(\d+(?:[.,]\d+)?)\s*([GM])B(?![a-z/])", line, re.I)
        if match and "DOWNLOADED" not in line.upper():
            value = float(match.group(1).replace(",", "."))
            gb = value if match.group(2).upper() == "G" else value / 1024
    return None if percent is None and gb is None else (percent, gb)


class Filter:
    """Downloads only go up. A value that goes down or jumps must be seen twice."""
    def __init__(self, jump):
        self.value = self.doubt = None
        self.jump = jump

    def add(self, new):
        if new is not None:
            fits = self.value is None or self.value <= new <= self.value + self.jump
            again = self.doubt is not None and self.doubt <= new <= self.doubt + self.jump
            if fits or again:
                self.value, self.doubt = new, None
            else:
                self.doubt = new
        return self.value


async def scan_async():
    engine = OcrEngine.try_create_from_language(Language("en-US")) or OcrEngine.try_create_from_user_profile_languages()
    for name, (hwnd, width, height, minimised) in windows().items():
        if not minimised:
            found = parse(await read(engine, capture(hwnd, width, height), width, height))
            if found:
                return found
    return None


def scan():
    return asyncio.run(scan_async())
