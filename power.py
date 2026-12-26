"""Shutdown timer, shutdown after a download, finish notice and sensor self-repair."""
import subprocess, time
import common

NO_WINDOW = 0x08000000


def run(*args):
    subprocess.Popen(args, creationflags=NO_WINDOW)


def shutdown(reason):
    run("shutdown", "/s", "/t", "60", "/c", f"AirPulse: {reason}. Shutting down in 60 seconds.")


def cancel():
    s = common.load()
    s["off_at"], s["off_after_download"] = 0, False
    common.save(s)
    run("shutdown", "/a")


def restart_sensors():
    run("schtasks", "/run", "/tn", "AirPulse-Heal")


def tick(complete, idle_seconds, notify):
    """Called every 5 seconds. `complete`: every downloaded game is 100% installed."""
    s = common.load()
    if s["off_at"] and time.time() >= s["off_at"]:
        late = time.time() - s["off_at"]
        s["off_at"] = 0
        common.save(s)
        if late < 120:                       # ignore a timer left over from before a restart
            shutdown("timer finished")
    # 3 quiet minutes, so a queued game has time to start.
    if complete and idle_seconds > 180:
        notify("Download finished")
        s = common.load()
        if s["off_after_download"]:
            s["off_after_download"] = False
            common.save(s)
            shutdown("download finished")
    return bool(s["off_at"] or s["off_after_download"])
