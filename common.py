import ctypes, json, os

DATA = os.environ.get("LOCALAPPDATA", ".")
SETTINGS = os.path.join(DATA, "AirPulse.json")
LOG = os.path.join(DATA, "AirPulse.log")
HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "airpulse.ico")
DEFAULTS = {"screen": True, "digits": "temp", "bar": "music", "unit": "C", "zeros": False,
            "rotate": False, "seconds": 5, "alarm": True, "limit": 85, "temp_word": "shown",
            "speed": 0.25, "sensitivity": 1.0, "follow_volume": True,
            "night": False, "night_from": 0, "night_to": 7, "autostart": True,
            "download": True, "dl_digits": "both", "dl_total": 0.0, "dl_done": 0.0,
            "dl_ocr": True, "dl_interval": 60,
            "off_at": 0, "off_after_download": False}
STATUS = os.path.join(DATA, "AirPulse.status")


def load():
    settings = dict(DEFAULTS)
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            settings.update(json.load(f))
    except (OSError, ValueError):
        pass
    return settings


def save(settings):
    with open(SETTINGS, "w", encoding="utf-8") as f:
        json.dump(settings, f)
