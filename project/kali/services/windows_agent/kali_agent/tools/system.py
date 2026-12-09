from __future__ import annotations

import os
import platform
import shutil
import socket
import time


def get_status(ctx, args: dict) -> dict:
    out = {
        "hostname": socket.gethostname(), "os": platform.platform(), "os_family": platform.system(), "machine": platform.machine(),
        "cpu_count": os.cpu_count(), "agent_version": ctx.version, "time_utc": int(time.time()),
        "cpu_percent": None, "memory": None, "uptime_s": None,
    }
    try:
        import psutil
        out["cpu_percent"] = psutil.cpu_percent(interval=0.2)
        vm = psutil.virtual_memory()
        out["memory"] = {"total": vm.total, "available": vm.available, "percent": vm.percent}
        out["uptime_s"] = int(time.time() - psutil.boot_time())
    except Exception:
        out["note"] = "install psutil for CPU/memory/uptime details"
    disks = []
    for r in ctx.indexer.roots():
        try:
            u = shutil.disk_usage(r["path"])
            disks.append({"root_id": r["id"], "total": u.total, "free": u.free})
        except OSError:
            pass
    out["disks"] = disks
    return out
