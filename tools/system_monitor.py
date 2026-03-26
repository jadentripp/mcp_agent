import asyncio
import os
import platform
import shutil
from datetime import datetime, timezone

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

mcp = FastMCP("System Monitor")


async def _shell(cmd: str) -> str:
    proc = await asyncio.create_subprocess_shell(
        cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
    return stdout.decode(errors="replace").strip()


@mcp.tool
async def system_overview(
    ctx: Context = CurrentContext(),
) -> dict:
    """Get a comprehensive system overview: OS, hardware, uptime, load, memory, disk."""
    info = {
        "os": platform.system(),
        "os_version": platform.mac_ver()[0] or platform.version(),
        "architecture": platform.machine(),
        "processor": platform.processor(),
        "python_version": platform.python_version(),
        "hostname": platform.node(),
        "cpu_count": os.cpu_count(),
    }

    if platform.system() == "Darwin":
        uptime = await _shell("uptime")
        info["uptime"] = uptime
        mem_raw = await _shell("sysctl -n hw.memsize")
        try:
            info["total_ram_gb"] = round(int(mem_raw) / (1024**3), 1)
        except ValueError:
            pass
    else:
        uptime = await _shell("uptime -p 2>/dev/null || uptime")
        info["uptime"] = uptime

    await ctx.info("Collected system overview")
    return info


@mcp.tool
async def memory_usage(
    ctx: Context = CurrentContext(),
) -> dict:
    """Get current memory (RAM) usage breakdown."""
    if platform.system() == "Darwin":
        vm = await _shell("vm_stat")
        lines = vm.splitlines()
        stats = {}
        for line in lines[1:]:
            if ":" in line:
                key, val = line.split(":", 1)
                val = val.strip().rstrip(".")
                try:
                    stats[key.strip()] = int(val)
                except ValueError:
                    pass
        page_size = 16384
        free = stats.get("Pages free", 0) * page_size
        active = stats.get("Pages active", 0) * page_size
        inactive = stats.get("Pages inactive", 0) * page_size
        wired = stats.get("Pages wired down", 0) * page_size
        total_raw = await _shell("sysctl -n hw.memsize")
        try:
            total = int(total_raw)
        except ValueError:
            total = free + active + inactive + wired

        used = active + wired
        return {
            "total_gb": round(total / (1024**3), 2),
            "used_gb": round(used / (1024**3), 2),
            "free_gb": round(free / (1024**3), 2),
            "active_gb": round(active / (1024**3), 2),
            "wired_gb": round(wired / (1024**3), 2),
            "inactive_gb": round(inactive / (1024**3), 2),
            "usage_percent": round(used / total * 100, 1) if total else 0,
        }
    else:
        raw = await _shell("free -b | head -2")
        lines = raw.splitlines()
        if len(lines) >= 2:
            parts = lines[1].split()
            total, used, free = int(parts[1]), int(parts[2]), int(parts[3])
            return {
                "total_gb": round(total / (1024**3), 2),
                "used_gb": round(used / (1024**3), 2),
                "free_gb": round(free / (1024**3), 2),
                "usage_percent": round(used / total * 100, 1) if total else 0,
            }
        return {"raw": raw}


@mcp.tool
async def disk_usage(
    path: str = "/",
    ctx: Context = CurrentContext(),
) -> dict:
    """Get disk usage for a given mount point."""
    usage = shutil.disk_usage(path)
    return {
        "path": path,
        "total_gb": round(usage.total / (1024**3), 2),
        "used_gb": round(usage.used / (1024**3), 2),
        "free_gb": round(usage.free / (1024**3), 2),
        "usage_percent": round(usage.used / usage.total * 100, 1),
    }


@mcp.tool
async def top_processes(
    count: int = 15,
    sort_by: str = "cpu",
    ctx: Context = CurrentContext(),
) -> str:
    """Get top running processes sorted by CPU or memory usage.

    sort_by: 'cpu' or 'mem'
    """
    if platform.system() == "Darwin":
        flag = "-o cpu" if sort_by == "cpu" else "-o rsize"
        raw = await _shell(f"ps aux {flag} | head -n {count + 1}")
    else:
        key = "%cpu" if sort_by == "cpu" else "%mem"
        raw = await _shell(f"ps aux --sort=-{key} | head -n {count + 1}")
    return raw


@mcp.tool
async def network_info(
    ctx: Context = CurrentContext(),
) -> str:
    """Get network interface information and active connections."""
    if platform.system() == "Darwin":
        ifconfig = await _shell("ifconfig | grep -E 'flags|inet ' | head -30")
        return ifconfig
    else:
        return await _shell("ip -brief addr 2>/dev/null || ifconfig 2>/dev/null | head -30")


@mcp.tool
async def port_check(
    port: int,
    ctx: Context = CurrentContext(),
) -> dict:
    """Check if a port is in use and which process is using it."""
    raw = await _shell(f"lsof -i :{port} -P -n 2>/dev/null | head -5")
    in_use = bool(raw.strip())
    return {"port": port, "in_use": in_use, "details": raw if in_use else "Port is free"}
