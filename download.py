"""Finds the running Steam / Epic download. state = (percent, done_gb) or None."""
import ctypes, glob, json, os, re, time
import psutil
import common
import power
import tray

GB = 1024 ** 3
state = None


def field(text, name):
    match = re.search(rf'"{name}"\s+"([^"]*)"', text)
    return match.group(1) if match else ""


def steam_libraries():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            root = winreg.QueryValueEx(key, "SteamPath")[0]
        with open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8") as f:
            paths = re.findall(r'"path"\s+"([^"]+)"', f.read())
        return [os.path.join(p.replace("\\\\", "\\"), "steamapps") for p in paths]
    except (ImportError, OSError):
        return []


def steam_download():
    """(id, bytes done according to Steam, total bytes) of the active download."""
    best = None
    for library in steam_libraries():          # includes libraries on D:
        for path in glob.glob(os.path.join(library, "appmanifest_*.acf")):
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                flags = int(field(text, "StateFlags") or 0)
                total = int(field(text, "BytesToDownload") or 0)
                done = int(field(text, "BytesDownloaded") or 0)
                folder = os.path.join(library, "downloading", field(text, "appid"))
                if not flags & (1024 | 1048576) or done >= total or not os.path.isdir(folder):
                    continue
                rank = (bool(flags & 1048576), os.path.getmtime(path))
                if best is None or rank > best[0]:
                    best = (rank, ("steam" + field(text, "appid"), done, total))
            except (OSError, ValueError):
                pass
    return best and best[1]


def folder_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


sizes = {}


def cached_size(path):
    """Walking a big game folder is costly: at most twice a minute."""
    when, value = sizes.get(path, (-60.0, 0))
    if time.monotonic() - when >= 30:
        value = folder_size(path)
        sizes[path] = (time.monotonic(), value)
    return value


def epic_download():
    """(id, bytes on disk, installed size). Epic publishes no download progress."""
    base = os.path.join(os.environ.get("PROGRAMDATA", ""), "Epic", "EpicGamesLauncher", "Data", "Manifests")
    for path in sorted(glob.glob(os.path.join(base, "*.item")), key=os.path.getmtime, reverse=True):
        try:
            with open(path, encoding="utf-8-sig") as f:
                item = json.load(f)
            if item.get("bIsIncompleteInstall") and item.get("InstallSize", 0) > 0:
                done = cached_size(item["InstallLocation"])
                return "epic" + os.path.basename(path), done, item["InstallSize"]
        except (OSError, ValueError, KeyError):
            pass
    return None


def received():
    """Bytes received per network adapter (adapters are not added up: VPNs count twice)."""
    return {n: c.bytes_recv for n, c in psutil.net_io_counters(pernic=True).items() if "Loopback" not in n}


def since(start):
    now = received()
    return max([now[n] - start[n] for n in now if n in start] + [0]) * 0.96   # minus packet headers


class Screen:
    """Numbers read from the store window, every `dl_interval` seconds."""
    def __init__(self):
        self.next = self.seen = 0.0
        self.result = None
        self.broken = False

    def update(self, interval, now):
        if now >= self.next and not self.broken:
            try:
                import ocr
                if self.result is None:
                    self.percent, self.gb = ocr.Filter(30), ocr.Filter(8)
                found = ocr.scan()
                if found:
                    percent, gb = self.percent.add(found[0]), self.gb.add(found[1])
                    self.result, self.seen = (percent or 0, gb or 0), now
            except ImportError:
                self.broken = True               # libraries missing or blocked
            except Exception:
                pass                             # try again next time
            self.next = now + (interval if self.result else min(interval, 30))
        if self.result and now - self.seen > 3 * interval + 30:
            done = self.result[0] >= 95
            if not done or now - self.seen > 3600:
                self.result = None
            else:
                return (100, self.result[1])
        return self.result


def is_complete(key):
    """What the store itself says: True = fully installed, False = not yet, None = removed."""
    try:
        if key.startswith("steam"):
            for library in steam_libraries():
                path = os.path.join(library, f"appmanifest_{key[5:]}.acf")
                if os.path.exists(path):
                    with open(path, encoding="utf-8", errors="ignore") as f:
                        flags = int(field(f.read(), "StateFlags") or 0)
                    return bool(flags & 4) and not flags & (2 | 1024 | 1048576)
            return None
        base = os.path.join(os.environ.get("PROGRAMDATA", ""), "Epic", "EpicGamesLauncher", "Data", "Manifests")
        with open(os.path.join(base, key[4:]), encoding="utf-8-sig") as f:
            return not json.load(f).get("bIsIncompleteInstall")
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return False


class Completion:
    """Remembers the games that really downloaded; done when all of them are installed."""
    def __init__(self):
        self.games, self.epic = set(), (None, 0)

    def update(self, busy):
        if busy:
            found = steam_download()
            if found:
                self.games.add(found[0])
            else:
                found = epic_download()
                if found:                              # only if its folder is growing
                    if found[0] == self.epic[0] and found[1] > self.epic[1]:
                        self.games.add(found[0])
                    self.epic = found[:2]
        states = {key: is_complete(key) for key in self.games}
        self.games = {key for key in self.games if states[key] is not None}
        return bool(self.games) and all(states[key] for key in self.games)


def watch(stop):
    global state
    key = start = manual = finished = None
    last_net, busy_at = received(), 0.0
    screen = Screen()
    games = Completion()
    while not stop.wait(5):
        s = common.load()
        now = time.monotonic()
        if since(last_net) / 5 > 200_000:        # more than 200 KB/s
            busy_at = now
        last_net = received()
        result = None
        if s["download"]:
            if s["dl_total"] > 0:                # sizes typed by the user
                wanted = (s["dl_total"], s["dl_done"])
                if manual != wanted:
                    manual, start = wanted, received()
                done = min(s["dl_done"] * GB + since(start), s["dl_total"] * GB)
                result = (done / (s["dl_total"] * GB) * 100, done / GB)
                key = None
            else:
                manual = None
                if s["dl_ocr"] and (now - busy_at < 90):
                    result = screen.update(s["dl_interval"], now)
                elif s["dl_ocr"] and screen.result and now - screen.seen < 600:
                    result = screen.result
            if result is None and s["dl_total"] <= 0:
                found = (steam_download() or epic_download()) if now - busy_at < 600 else None
                if found and now - busy_at < 600:        # not paused
                    name, done, total = found
                    if name.startswith("steam"):
                        if key != (name, done):          # Steam refreshed its own number
                            key, start = (name, done), received()
                        done = min(done + since(start), total * 0.99)
                    result = (min(99, done / total * 100), done / GB)
                    finished = (now, total / GB, result[0])
                elif finished and not found and finished[2] >= 95 and now - finished[0] < 3600:
                    result = (100, finished[1])          # finished: keep the bar full
        state = result
        # Keep the PC awake while downloading (the screen may still lock or turn off).
        complete = games.update(now - busy_at < 30)
        if complete:
            result = state = (100, result[1] if result else 0)
        pending = power.tick(complete, now - busy_at, tray.notify)
        if complete and now - busy_at > 180:
            games.games.clear()
        awake = pending or (result is not None and result[0] < 100)
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if awake else 0x80000000)
