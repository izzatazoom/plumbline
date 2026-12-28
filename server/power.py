"""Is the laptop plugged in? Read only: this never changes a Windows setting."""
import ctypes


class _Status(ctypes.Structure):
    _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte), ("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]


def battery():
    """Charge in percent while running on battery. None when plugged in or unknown."""
    try:
        s = _Status()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s)) and s.ac == 0:
            return int(s.percent) if s.percent <= 100 else 0
    except (AttributeError, OSError):
        pass
    return None
