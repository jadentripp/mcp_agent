import asyncio
import os
import shlex
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

from tools.audit import write_audit

mcp = FastMCP("Shell")


def _resolve_cwd(cwd: str | None) -> str:
    if cwd:
        return str(Path(os.path.expandvars(os.path.expanduser(cwd))).resolve())
    return str(Path.home())


@mcp.tool
async def run_command(
    command: str,
    cwd: str | None = None,
    timeout: int = 30,
    ctx: Context = CurrentContext(),
) -> dict:
    """Execute a shell command and return stdout, stderr, and exit code.

    Runs in the given directory (defaults to home). Timeout in seconds.
    """
    resolved_cwd = _resolve_cwd(cwd)
    await ctx.info(f"Running: {command}")

    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=resolved_cwd,
            env={**os.environ},
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        write_audit(
            "sh",
            "run_command",
            "error",
            details={"command": command[:500], "cwd": resolved_cwd},
            error=f"timeout after {timeout}s",
        )
        return {
            "command": command,
            "cwd": resolved_cwd,
            "error": f"Command timed out after {timeout}s",
            "exit_code": -1,
        }
    except Exception as e:
        write_audit(
            "sh",
            "run_command",
            "error",
            details={"command": command[:500], "cwd": resolved_cwd},
            error=str(e),
        )
        return {"command": command, "cwd": resolved_cwd, "error": str(e), "exit_code": -1}

    stdout_text = stdout.decode(errors="replace").strip()
    stderr_text = stderr.decode(errors="replace").strip()

    # Truncate very long output
    if len(stdout_text) > 20_000:
        stdout_text = stdout_text[:20_000] + "\n... (truncated)"
    if len(stderr_text) > 5_000:
        stderr_text = stderr_text[:5_000] + "\n... (truncated)"

    write_audit(
        "sh",
        "run_command",
        "ok" if proc.returncode == 0 else "partial",
        details={
            "command": command[:500],
            "cwd": resolved_cwd,
            "exit_code": proc.returncode,
        },
    )
    return {
        "command": command,
        "cwd": resolved_cwd,
        "exit_code": proc.returncode,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


@mcp.tool
async def run_script(
    script: str,
    interpreter: str = "bash",
    cwd: str | None = None,
    timeout: int = 30,
    ctx: Context = CurrentContext(),
) -> dict:
    """Execute a multi-line script using the specified interpreter.

    Useful for running complex multi-step operations.
    Interpreters: bash, python3, zsh, sh.
    """
    resolved_cwd = _resolve_cwd(cwd)
    await ctx.info(f"Running {interpreter} script ({len(script)} chars)")

    try:
        proc = await asyncio.create_subprocess_exec(
            interpreter,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=resolved_cwd,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(input=script.encode()), timeout=timeout
        )
    except asyncio.TimeoutError:
        proc.kill()
        write_audit(
            "sh",
            "run_script",
            "error",
            details={"interpreter": interpreter, "cwd": resolved_cwd},
            error=f"timeout after {timeout}s",
        )
        return {"error": f"Script timed out after {timeout}s", "exit_code": -1}
    except Exception as e:
        write_audit(
            "sh",
            "run_script",
            "error",
            details={"interpreter": interpreter, "cwd": resolved_cwd},
            error=str(e),
        )
        return {"error": str(e), "exit_code": -1}

    stdout_text = stdout.decode(errors="replace").strip()
    stderr_text = stderr.decode(errors="replace").strip()

    if len(stdout_text) > 20_000:
        stdout_text = stdout_text[:20_000] + "\n... (truncated)"

    write_audit(
        "sh",
        "run_script",
        "ok" if proc.returncode == 0 else "partial",
        details={
            "interpreter": interpreter,
            "cwd": resolved_cwd,
            "exit_code": proc.returncode,
            "chars": len(script),
        },
    )
    return {
        "interpreter": interpreter,
        "exit_code": proc.returncode,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


@mcp.tool
async def which(
    program: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Check if a program is installed and return its path."""
    import shutil

    path = shutil.which(program)
    return {
        "program": program,
        "installed": path is not None,
        "path": path,
    }


@mcp.tool
async def environment_variable(
    name: str,
    ctx: Context = CurrentContext(),
) -> dict:
    """Get the value of an environment variable."""
    value = os.environ.get(name)
    return {
        "name": name,
        "exists": value is not None,
        "value": value,
    }
