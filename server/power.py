"""Is the laptop plugged in? Read only: this never changes a computer setting."""
import ctypes, sys
from pathlib import Path

SUPPLY = Path("/sys/class/power_supply")                       # where Linux lists chargers and batteries


class _Status(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]


def battery():
    """Charge in percent while running on battery. None when plugged in or unknown."""
    if sys.platform != "win32":
        return _linux(SUPPLY)
    try:
        s = _Status()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) and s.ac == 0:
            return int(s.percent) if s.percent <= 100 else 0
    except (AttributeError, OSError):
        pass
    return None


def _linux(folder):
    def read(d, name):
        try:
            return (d / name).read_text().strip()
        except OSError:
            return ""
    all_ = sorted(folder.iterdir()) if folder.is_dir() else []
    if any(read(d, "type") in ("Mains", "USB") and read(d, "online") == "1" for d in all_):
        return None
    b = [d for d in all_ if read(d, "type") == "Battery" and read(d, "scope") != "Device" and read(d, "status") == "Discharging"]      # a mouse has a battery too
    c = [int(x) for x in (read(d, "capacity") for d in b) if x.isdigit()]
    return min(c) if c else (0 if b else None)
