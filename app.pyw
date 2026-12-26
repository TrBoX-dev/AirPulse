import ctypes, json, os, subprocess, sys, time
import tkinter as tk
from tkinter import ttk

import common
import power

ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AirPulse")
ctypes.windll.kernel32.CreateMutexW(None, False, "AirPulseWindow")
if ctypes.windll.kernel32.GetLastError() == 183:
    sys.exit()
subprocess.Popen([sys.executable, os.path.join(common.HERE, "engine.pyw")])   # no-op if running

BG, CARD, FG, BLUE = "#10151f", "#1b2331", "#e8eef8", "#0f6bdc"
s = common.load()
root = tk.Tk()
root.title("AirPulse")
root.iconbitmap(default=common.ICON)
root.configure(bg=BG, padx=18, pady=14)
root.resizable(False, False)
style = ttk.Style()
style.theme_use("clam")
style.configure(".", background=CARD, foreground=FG, font=("Segoe UI", 10))
style.map(".", background=[("active", CARD)])
style.configure("TCombobox", fieldbackground=BG, background=CARD, arrowcolor=FG)
style.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)])
variables = {}


def changed(*_):
    s.update(common.load())
    for key, (var, convert) in variables.items():
        try:
            s[key] = convert(var.get())
        except (ValueError, tk.TclError, KeyError):
            pass
    common.save(s)


def card(title, column, row):
    box = tk.Frame(root, bg=CARD, padx=14, pady=10)
    box.grid(column=column, row=row, sticky="nsew", padx=5, pady=5)
    tk.Label(box, text=title, bg=CARD, fg="#6fb0ff", font=("Segoe UI Semibold", 12)).pack(anchor="w")
    return box


def check(box, key, text):
    var = tk.BooleanVar(value=s[key])
    variables[key] = (var, bool)
    ttk.Checkbutton(box, text=text, variable=var, command=changed).pack(anchor="w", pady=2)


def choice(box, key, text, options):
    names = {value: name for name, value in options.items()}
    var = tk.StringVar(value=names.get(s[key], next(iter(options))))
    variables[key] = (var, options.__getitem__)
    ttk.Label(box, text=text).pack(anchor="w")
    combo = ttk.Combobox(box, textvariable=var, values=list(options), state="readonly", width=26)
    combo.pack(anchor="w", pady=(0, 6))
    combo.bind("<<ComboboxSelected>>", changed)


def slider(box, key, text, low, high, step, convert):
    var = tk.DoubleVar(value=s[key])
    variables[key] = (var, convert)
    ttk.Label(box, text=text).pack(anchor="w")
    tk.Scale(box, variable=var, from_=low, to=high, resolution=step, orient="horizontal", length=210,
             command=changed, bg=CARD, fg=FG, troughcolor=BG, highlightthickness=0, bd=0,
             activebackground=BLUE).pack(anchor="w")


hours = {f"{h:02d}:00": h for h in range(24)}
box = card("Display", 0, 0)
check(box, "screen", "Screen on")
choice(box, "digits", "Numbers show", {"CPU temperature": "temp", "CPU usage %": "cpu",
       "RAM usage %": "ram", "Volume %": "volume", "Nothing": "off"})
choice(box, "bar", "Bar shows", {"Music beat": "music", "CPU usage": "cpu", "RAM usage": "ram",
       "CPU temperature": "temp", "Volume": "volume", "Always full": "full", "Off": "off"})
choice(box, "unit", "Temperature unit", {"Celsius °C": "C", "Fahrenheit °F": "F"})
check(box, "zeros", "Leading zeros (052)")

box = card("Music", 1, 0)
slider(box, "speed", "Speed", 0.08, 0.9, 0.01, float)
slider(box, "sensitivity", "Sensitivity", 0.5, 1.8, 0.05, float)
check(box, "follow_volume", "Bar limit follows Windows volume")

box = card("Effects", 0, 1)
check(box, "rotate", "Rotate numbers: temp, CPU, RAM")
slider(box, "seconds", "Seconds each", 2, 15, 1, int)
check(box, "alarm", "Blink when CPU is hot")
slider(box, "limit", "Alarm temperature °C", 60, 100, 1, int)
choice(box, "temp_word", "TEMP word", {"Shown": "shown", "Hidden, digits blink": "blink",
       "Hidden, show USAGE %": "usage"})

box = card("System", 1, 1)
check(box, "autostart", "Start with Windows")
check(box, "night", "Turn screen off at night")
choice(box, "night_from", "From", hours)
choice(box, "night_to", "To", hours)
box = card("Download mode", 2, 0)
check(box, "download", "Show Steam / Epic downloads")
choice(box, "dl_digits", "Numbers show", {"1: GB downloaded": "gb", "2: Percent": "percent", "3: GB and % (every 5 s)": "both"})
check(box, "dl_ocr", "Read numbers from the store window")
slider(box, "dl_interval", "Read every (seconds)", 30, 300, 30, int)
ttk.Label(box, text="More accurate: type the sizes from the store").pack(anchor="w", pady=(8, 0))
for key, text in (("dl_total", "Total GB (0 = automatic)"), ("dl_done", "Already downloaded GB")):
    ttk.Label(box, text=text).pack(anchor="w")
    var = tk.StringVar(value=f"{s[key]:g}")
    variables[key] = (var, float)
    entry = ttk.Entry(box, textvariable=var, width=12, foreground="black")
    entry.pack(anchor="w", pady=(0, 6))
    entry.bind("<Return>", changed)
    entry.bind("<FocusOut>", changed)
ttk.Button(box, text="Apply", command=changed).pack(anchor="w")

ttk.Button(root.grid_slaves(column=1, row=1)[0], text="Restart sensors", command=power.restart_sensors).pack(anchor="w", pady=8)

box = card("Shut down PC", 2, 1)
hours_left, minutes_left = tk.StringVar(value="0"), tk.StringVar(value="0")
for text, var, top in (("Hours", hours_left, 23), ("Minutes", minutes_left, 59)):
    ttk.Label(box, text=text).pack(anchor="w")
    ttk.Spinbox(box, from_=0, to=top, textvariable=var, width=8, foreground="black").pack(anchor="w")


def start_timer():
    try:
        seconds = int(hours_left.get()) * 3600 + int(minutes_left.get()) * 60
    except ValueError:
        return
    if seconds > 0:
        s.update(common.load())
        s["off_at"] = time.time() + seconds
        common.save(s)


ttk.Button(box, text="Start timer", command=start_timer).pack(anchor="w", pady=(8, 2))
ttk.Button(box, text="Cancel shutdown", command=power.cancel).pack(anchor="w", pady=2)
check(box, "off_after_download", "Shut down when download finishes")
timer_label = ttk.Label(box, text="")
timer_label.pack(anchor="w", pady=6)
status = tk.Label(root, bg=BG, fg="#9fb3cc", font=("Segoe UI", 10))
status.grid(column=0, row=2, columnspan=3, sticky="w", padx=5)


def refresh():
    now = common.load()
    variables["off_after_download"][0].set(now["off_after_download"])
    left = int(now["off_at"] - time.time())
    timer_label.config(text=f"Shutdown in {left // 3600}h {left % 3600 // 60:02d}m" if left > 0 else "No timer")
    text = "AirPulse engine: not responding"
    try:
        with open(common.STATUS, encoding="utf-8") as f:
            info = json.load(f)
        if time.time() - info["time"] < 8:
            temp, dl = info["temp"], info["download"]
            text = "Cooler: connected   |   CPU: " + (f"{temp:.0f} °C" if temp is not None else "no reading")
            text += f"   |   Download: {dl[0]:.0f}% ({dl[1]:.1f} GB)" if dl else "   |   Download: none"
    except (OSError, ValueError):
        pass
    status.config(text=text)
    root.after(2000, refresh)


refresh()
root.mainloop()
