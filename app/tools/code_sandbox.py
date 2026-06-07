# app/tools/code_sandbox.py
import asyncio
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Security ──────────────────────────────────────────────────────────────────

BLOCKED_IMPORTS = {
    "os", "sys", "subprocess", "shutil", "socket", "requests",
    "httpx", "urllib", "ftplib", "smtplib", "pickle", "shelve",
    "importlib", "ctypes", "multiprocessing", "threading",
}

BLOCKED_PATTERNS = [
    r"__import__\s*\(",
    r"eval\s*\(",
    r"exec\s*\(",
    r"open\s*\(",
    r"compile\s*\(",
]


def strip_dangerous_code(code: str) -> tuple[str, list[str]]:
    """
    Removes blocked imports and raises if dangerous patterns are found.
    Returns (cleaned_code, list_of_warnings).
    """
    warnings = []
    cleaned_lines = []

    for line in code.splitlines():
        stripped = line.strip()

        # Check import statements
        is_blocked = False
        for mod in BLOCKED_IMPORTS:
            if re.match(rf"^\s*import\s+{mod}(\s|$|\.)", line) or \
               re.match(rf"^\s*from\s+{mod}(\s|$|\.)", line):
                warnings.append(f"Blocked import removed: {stripped!r}")
                is_blocked = True
                break

        if not is_blocked:
            cleaned_lines.append(line)

    cleaned_code = "\n".join(cleaned_lines)

    # Check for dangerous patterns after import stripping
    for pattern in BLOCKED_PATTERNS:
        if re.search(pattern, cleaned_code):
            raise ValueError(f"Dangerous pattern detected: {pattern}")

    return cleaned_code, warnings


# ── Sandbox ───────────────────────────────────────────────────────────────────

class SandboxResult:
    def __init__(self, stdout: str, stderr: str, exit_code: int, warnings: list[str]):
        self.stdout = stdout
        self.stderr = stderr
        self.exit_code = exit_code
        self.warnings = warnings
        self.success = exit_code == 0

    def __repr__(self):
        return (
            f"SandboxResult(success={self.success}, "
            f"exit_code={self.exit_code}, "
            f"stdout={self.stdout[:80]!r})"
        )


async def run_code(code: str, timeout: float = 10.0) -> SandboxResult:
    """
    Strips dangerous imports, writes code to a temp file,
    and runs it in a subprocess with a timeout.
    """
    try:
        cleaned_code, warnings = strip_dangerous_code(code)
    except ValueError as e:
        logger.warning(f"Code rejected by sandbox: {e}")
        return SandboxResult(stdout="", stderr=str(e), exit_code=1, warnings=[])

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False
    ) as tmp:
        tmp.write(cleaned_code)
        tmp_path = Path(tmp.name)

    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(tmp_path),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            logger.warning(f"Sandbox timeout after {timeout}s")
            return SandboxResult(
                stdout="",
                stderr=f"Execution timed out after {timeout}s",
                exit_code=1,
                warnings=warnings,
            )

        return SandboxResult(
            stdout=stdout_bytes.decode(),
            stderr=stderr_bytes.decode(),
            exit_code=proc.returncode,
            warnings=warnings,
        )
    finally:
        tmp_path.unlink(missing_ok=True)