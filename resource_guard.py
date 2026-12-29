"""Dynamic cross-platform 80% CPU/RAM overuse protection."""
import os
import sys
import time


def get_total_ram_bytes():
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        elif sys.platform.startswith("win"):
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(stat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return int(stat.ullTotalPhys)
    except Exception:
        pass
    return 0


def get_avail_ram_bytes():
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemAvailable:"):
                        return int(line.split()[1]) * 1024
        elif sys.platform.startswith("win"):
            import ctypes
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(stat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return int(stat.ullAvailPhys)
    except Exception:
        pass
    return 0


def get_cpu_count():
    return os.cpu_count() or 4


def get_load_percent():
    try:
        if hasattr(os, "getloadavg"):
            avg1 = os.getloadavg()[0]
            cores = get_cpu_count()
            return int(min(100, (avg1 / max(1, cores)) * 100))
    except Exception:
        pass
    return 0


def check_budget(max_percent=80):
    max_percent = max(10, min(100, int(max_percent or 80)))
    total = get_total_ram_bytes()
    avail = get_avail_ram_bytes()
    cpu_count = get_cpu_count()
    max_threads = max(1, int(cpu_count * (max_percent / 100.0)))
    if total > 0 and avail > 0:
        used_pct = int(((total - avail) / total) * 100)
        if used_pct >= max_percent:
            return {
                "ok": False,
                "reason": f"System memory usage is at {used_pct}% (limit {max_percent}%). Wait for RAM to free up or lower context.",
                "used_pct": used_pct,
                "max_percent": max_percent,
                "max_threads": max_threads,
            }
    return {"ok": True, "used_pct": 0, "max_percent": max_percent, "max_threads": max_threads}
