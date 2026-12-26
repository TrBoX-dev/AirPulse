import ctypes, json, os, re, sys, threading, time, urllib.request

import hid
import psutil
from comtypes import CLSCTX_ALL
from pycaw.api.endpointvolume import IAudioEndpointVolume, IAudioMeterInformation
from pycaw.pycaw import AudioUtilities

import common
import download
import power

# Sensor names, best first: AMD, then Intel.
SENSORS = ("Core (Tctl/Tdie)", "Core (Tctl)", "Core (Tdie)", "CPU Package", "Core Average")


def read_temps(node, found):
    value = str(node.get("Value", ""))
    match = re.search(r"\d+([.,]\d+)?", value)
    if match and "\u00b0C" in value:
        found.setdefault(node.get("Text", ""), float(match.group().replace(",", ".")))
    for child in node.get("Children", []):
        read_temps(child, found)
    return found


def find_temp(data):
    found = read_temps(data, {})
    return next((found[name] for name in SENSORS if name in found), None)


cpu_temp = None
want_temp = True
stop = threading.Event()


def log(text):
    try:
        big = os.path.exists(common.LOG) and os.path.getsize(common.LOG) > 100_000
        with open(common.LOG, "w" if big else "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def watch_temperature():
    global cpu_temp
    missing, repairs = time.monotonic(), 0
    while not stop.is_set():
        if want_temp:
            try:
                with urllib.request.urlopen("http://127.0.0.1:8085/data.json", timeout=1) as reply:
                    value = find_temp(json.load(reply))
            except (OSError, ValueError):
                value = None
            if (value is None) != (cpu_temp is None):
                log("CPU temperature: " + ("not available" if value is None else "OK"))
            cpu_temp = value
            if value is not None:
                missing, repairs = time.monotonic(), 0
            elif time.monotonic() - missing > 60 * (1 + repairs * 4) and repairs < 3:
                missing, repairs = time.monotonic(), repairs + 1
                log("No temperature: restarting the sensors")
                power.restart_sensors()
        stop.wait(2)


def open_audio(kind):
    speakers = AudioUtilities.GetSpeakers()
    device = getattr(speakers, "_dev", speakers)
    return device.Activate(kind._iid_, CLSCTX_ALL, None).QueryInterface(kind)


def is_night(s):
    hour, a, b = time.localtime().tm_hour, s["night_from"], s["night_to"]
    return s["night"] and (a <= hour < b if a <= b else hour >= a or hour < b)


def frame(s, values, music_bar, now, dl=None):
    """Build the 64-byte report: [16, symbol, bar, d1, d2, d3, alarm]."""
    data = [0] * 64
    data[0] = 16
    if s["screen"] and dl:               # download mode wins, also at night
        percent, gb = dl
        show = s["dl_digits"]
        if show == "both":
            show = ("gb", "percent")[int(now / 5) % 2]
        n = min(999, int(gb if show == "gb" else percent))
        data[1], data[2] = 76, min(10, int(percent // 10))
        data[3:6] = [n // 100 or 10, n // 10 % 10 if n >= 10 else 10, n % 10]
        return data
    if not s["screen"] or is_night(s):
        return data                      # symbol 0 blanks the screen
    source = s["digits"]
    if s["rotate"]:
        source = ("temp", "cpu", "ram")[int(now / max(2, s["seconds"])) % 3]
    temp = values["temp"]
    value = values.get(source)
    if source == "temp":
        data[1] = 35 if s["unit"] == "F" else 19
        if s["temp_word"] == "usage":
            data[1] = 76                 # steady digits; shows USAGE % instead of TEMP
        if value is not None and s["unit"] == "F":
            value = value * 9 / 5 + 32
    else:
        data[1] = 76
    if source == "off":
        digits = [10, 10, 10]
    elif value is None:
        digits = [12, 12, 12]            # dashes: no reading yet
    else:
        n = max(0, min(999, int(round(value))))
        digits = [n // 100, n // 10 % 10, n % 10]
        if not s["zeros"]:
            if n < 100:
                digits[0] = 10
            if n < 10:
                digits[1] = 10
    bar = s["bar"]
    level = {"off": 0, "full": 10, "music": music_bar}.get(bar)
    if level is None:
        level = min(100, values.get(bar) or 0) / 10
    data[2] = max(0, min(10, int(level + 0.5)))
    data[3:6] = digits
    if s["alarm"] and temp is not None and temp >= s["limit"]:
        data[6] = 1
    elif source == "temp" and s["temp_word"] == "blink":
        data[6] = 2                      # TEMP hidden, digits blink
    return data


def run():
    global want_temp
    device = hid.device()
    device.open(0x3633, 0x0001)
    loudest = quietest = bar = refresh = check = sent = 0.0
    last = None
    heard = told = 0.0
    values = {"temp": None, "cpu": 0, "ram": 0, "volume": 0}
    try:
        if device.write([16, 170] + [0] * 62) < 0:
            raise OSError("cannot write to the cooler")
        log("Running")
        while not stop.is_set():
            now = time.monotonic()
            if now > refresh:
                meter, volume = open_audio(IAudioMeterInformation), open_audio(IAudioEndpointVolume)
                refresh = now + 10
            if now > check:
                check = now + 0.5
                s = common.load()
                want_temp = s["alarm"] or s["rotate"] or "temp" in (s["digits"], s["bar"])
                values["cpu"] = psutil.cpu_percent()
                values["ram"] = psutil.virtual_memory().percent
                values["volume"] = 0 if volume.GetMute() else round(volume.GetMasterVolumeLevelScalar() * 100)
            values["temp"] = cpu_temp
            music = s["bar"] == "music" and s["screen"] and not is_night(s)
            if music:
                level = meter.GetPeakValue()
                if level > 0.005:
                    heard = now
                loudest = max(level, loudest * 0.995)
                quietest = min(level, quietest + (loudest - quietest) * 0.02)
                top = 10 * (values["volume"] / 100) ** 0.5 if s["follow_volume"] else 10
                beat = max(0.0, level - quietest) / max(loudest - quietest, 0.15)
                target = min(1.0, beat ** 1.5 * s["sensitivity"]) * top if level > 0.005 else 0.0
                bar += (target - bar) * (min(1.0, s["speed"] * 2.8) if target > bar else s["speed"])
                bar = min(bar, top)
            data = frame(s, values, bar, now, download.state)
            if now > told:               # status line, only while the window is open
                told = now + 2
                window = ctypes.windll.kernel32.OpenMutexW(0x100000, False, "AirPulseWindow")
                if window:
                    ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(window))
                    with open(common.STATUS, "w", encoding="utf-8") as f:
                        json.dump({"time": time.time(), "temp": cpu_temp, "download": download.state}, f)
            if data != last or now > sent + 0.5:
                if device.write(data) < 0:
                    raise OSError("cannot write to the cooler")
                last, sent = data, now
            stop.wait(0.02 if music and now - heard < 3 else 0.25)
    finally:
        device.close()


def main():
    if "--logon" in sys.argv and not common.load()["autostart"]:
        return
    ctypes.windll.kernel32.CreateMutexW(None, False, "AirPulseEngine")
    if ctypes.windll.kernel32.GetLastError() == 183:      # already running
        return
    # Never compete with games for the processor.
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.SetPriorityClass(kernel.GetCurrentProcess(), 0x4000)     # below normal
    import tray
    threading.Thread(target=tray.run, args=(stop,), daemon=True).start()
    threading.Thread(target=watch_temperature, daemon=True).start()
    threading.Thread(target=download.watch, args=(stop,), daemon=True).start()
    last_error = None
    while not stop.is_set():
        try:
            run()
        except Exception as error:
            if str(error) != last_error:
                last_error = str(error)
                log("Waiting: " + last_error)
            stop.wait(5)


if __name__ == "__main__":
    main()
