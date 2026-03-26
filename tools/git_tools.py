import asyncio
import os
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.dependencies import CurrentContext

mcp = FastMCP("Git")


async def _git(args: str, cwd: str) -> dict:
    """Run a git command and return parsed output."""
    proc = await asyncio.create_subprocess_shell(
        f"git {args}",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
    )
    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=15)
    return {
        "exit_code": proc.returncode,
        "stdout": stdout.decode(errors="replace").strip(),
        "stderr": stderr.decode(errors="replace").strip(),
    }


def _resolve_repo(repo_path: str | None) -> str:
    if repo_path:
        return str(Path(os.path.expanduser(repo_path)).resolve())
    return os.getcwd()


@mcp.tool
async def git_status(
    repo_path: str | None = None,
    ctx: Context = CurrentContext(),
) -> dict:
    """Get the full git status of a repository: branch, staged, unstaged,
    untracked files, and ahead/behind counts.
    """
    cwd = _resolve_repo(repo_path)
    result = await _git("status --porcelain=v2 --branch", cwd)
    if result["exit_code"] != 0:
        return {"error": result["stderr"], "cwd": cwd}

    lines = result["stdout"].splitlines()
    branch = ""
    upstream = ""
    ahead = behind = 0
    staged = []
    unstaged = []
    untracked = []

    for line in lines:
        if line.startswith("# branch.head "):
            branch = line.split(" ", 2)[2]
        elif line.startswith("# branch.upstream "):
            upstream = line.split(" ", 2)[2]
        elif line.startswith("# branch.ab "):
            parts = line.split()
            ahead = int(parts[2].lstrip("+"))
            behind = abs(int(parts[3].lstrip("-")))
        elif line.startswith("1 ") or line.startswith("2 "):
            parts = line.split()
            xy = parts[1]
            filename = parts[-1]
            if xy[0] != ".":
                staged.append({"file": filename, "status": xy[0]})
            if xy[1] != ".":
                unstaged.append({"file": filename, "status": xy[1]})
        elif line.startswith("? "):
            untracked.append(line[2:])

    await ctx.info(f"Git status: {branch} ({len(staged)} staged, {len(unstaged)} unstaged, {len(untracked)} untracked)")
    return {
        "cwd": cwd,
        "branch": branch,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "clean": not staged and not unstaged and not untracked,
    }


@mcp.tool
async def git_log(
    repo_path: str | None = None,
    count: int = 10,
    oneline: bool = False,
    ctx: Context = CurrentContext(),
) -> list[dict] | str:
    """Get recent git commits.

    Returns structured commit data or a compact one-line format.
    """
    cwd = _resolve_repo(repo_path)
    if oneline:
        result = await _git(f"log --oneline -n {count}", cwd)
        return result["stdout"] if result["exit_code"] == 0 else result["stderr"]

    fmt = "%H%n%an%n%ae%n%aI%n%s"
    result = await _git(f'log --format="{fmt}" -n {count}', cwd)
    if result["exit_code"] != 0:
        return [{"error": result["stderr"]}]

    raw = result["stdout"].strip().strip('"')
    commits = []
    lines = raw.splitlines()
    i = 0
    while i + 4 < len(lines):
        commits.append({
            "hash": lines[i],
            "author": lines[i + 1],
            "email": lines[i + 2],
            "date": lines[i + 3],
            "message": lines[i + 4],
        })
        i += 5

    await ctx.info(f"Retrieved {len(commits)} commits")
    return commits


@mcp.tool
async def git_diff(
    repo_path: str | None = None,
    staged: bool = False,
    file: str | None = None,
    ctx: Context = CurrentContext(),
) -> str:
    """Get the current git diff.

    Use staged=True for staged changes. Optionally scope to a single file.
    """
    cwd = _resolve_repo(repo_path)
    cmd = "diff --stat"
    if staged:
        cmd += " --cached"
    if file:
        cmd += f" -- {file}"
    result = await _git(cmd, cwd)
    if result["exit_code"] != 0:
        return result["stderr"]

    detail_cmd = "diff"
    if staged:
        detail_cmd += " --cached"
    if file:
        detail_cmd += f" -- {file}"
    detail = await _git(detail_cmd, cwd)

    diff_text = detail["stdout"]
    if len(diff_text) > 15_000:
        diff_text = diff_text[:15_000] + "\n... (truncated)"

    return f"--- Summary ---\n{result['stdout']}\n\n--- Diff ---\n{diff_text}"


@mcp.tool
async def git_branches(
    repo_path: str | None = None,
    ctx: Context = CurrentContext(),
) -> dict:
    """List all git branches and identify the current one."""
    cwd = _resolve_repo(repo_path)
    result = await _git("branch -a --format='%(refname:short) %(HEAD)'", cwd)
    if result["exit_code"] != 0:
        return {"error": result["stderr"]}

    branches = []
    current = ""
    for line in result["stdout"].splitlines():
        line = line.strip().strip("'")
        if line.endswith(" *"):
            name = line[:-2].strip()
            current = name
            branches.append(name)
        else:
            branches.append(line.strip())

    return {"current": current, "branches": branches}


@mcp.tool
async def git_show(
    commit: str = "HEAD",
    repo_path: str | None = None,
    ctx: Context = CurrentContext(),
) -> str:
    """Show details of a specific commit (message, author, diff stat)."""
    cwd = _resolve_repo(repo_path)
    result = await _git(f"show --stat {commit}", cwd)
    text = result["stdout"] if result["exit_code"] == 0 else result["stderr"]
    if len(text) > 10_000:
        text = text[:10_000] + "\n... (truncated)"
    return text
