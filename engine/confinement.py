"""Native CLI launch boundary. No direct account/config reads by this app.

An operator must explicitly opt in to a subscription tool maintaining its own
auth/runtime cache. This is NOT an OS-level write sandbox. Never enable on a
web host. Prompts are stdin only; no raw vendor event logs are persisted.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess

_ROOT = Path(__file__).resolve().parents[1]


def _check_cwd(cwd: Path) -> Path:
    tmp = _ROOT / "tmp"
    if (not cwd.is_absolute() or cwd.parent.parent != tmp or cwd.name != "cwd"
            or cwd.resolve() != cwd or tmp.resolve() != tmp or any(cwd.iterdir())):
        raise PermissionError("A new empty project tmp/<run>/cwd is required.")
    scratch = cwd.parent / "local"
    if not scratch.is_dir() or scratch.resolve() != scratch:
        raise PermissionError("The scratch directory must remain in the project.")
    return scratch


def run_cli(argv: list[str], *, cwd: Path, env: dict[str, str], input: bytes,
            timeout: float, allow_dev_append=False) -> subprocess.CompletedProcess[bytes]:
    """Launch only a fixed, tool-disabled native CLI template."""
    from .providers import DEFAULT_MODELS, build_cli

    if (os.getenv("SKILL_FUSION_ALLOW_NATIVE_CACHE") != "1"
            or os.getenv("SKILL_FUSION_LOCAL_CLI") != "1"
            or os.getenv("RENDER") or os.getenv("SKILL_FUSION_MODE") == "trial"):
        raise PermissionError("Native CLI use requires explicit local approval.")
    cwd = Path(cwd)
    scratch = _check_cwd(cwd)
    if not argv or argv[0] not in {"claude", "codex"} or not 0 < timeout <= 1200:
        raise PermissionError("Unsupported CLI request.")
    provider = argv[0] + "_cli"
    permit_append = allow_dev_append and provider == "claude_cli"
    if (os.getenv(provider.upper() + "_VERIFIED") != "1"
            or argv != build_cli(provider, DEFAULT_MODELS[provider], cwd, append_no_tools=permit_append)):
        raise PermissionError("A verified, pinned provider is required.")
    if any(any(a in t for a in "\x00\r\n&|><%!^") for t in argv):
        raise PermissionError("Unsafe shell metacharacters in CLI options.")
    executable = shutil.which(argv[0], path=env.get("PATH"))
    if not executable:
        raise FileNotFoundError(argv[0])
    if cwd in Path(executable).absolute().parents or _ROOT in Path(executable).absolute().parents:
        raise PermissionError("Refusing a project-supplied CLI.")
    if any(x in executable for x in '&|<>%!^"'):
        raise PermissionError("Unsafe launcher path.")
    safe_env = {**env, "TMP": str(scratch), "TEMP": str(scratch), "TMPDIR": str(scratch),
                "DISABLE_AUTOUPDATER": "1", "DISABLE_TELEMETRY": "1",
                "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "GIT_CEILING_DIRECTORIES": str(_ROOT)}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with subprocess.Popen([executable, *argv[1:]], cwd=cwd, env=safe_env,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, shell=False, creationflags=flags) as child:
        try:
            out, err = child.communicate(input=input, timeout=timeout)
        except subprocess.TimeoutExpired:
            # A .cmd launcher may spawn a second process. Stop only our child tree.
            if os.name == "nt" and child.poll() is None:
                subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
                                "/PID", str(child.pid), "/T", "/F"],
                               capture_output=True, timeout=8, creationflags=flags, cwd=cwd)
            if child.poll() is None:
                child.kill()
            raise subprocess.TimeoutExpired([argv[0]], timeout) from None
        return subprocess.CompletedProcess([argv[0]], child.returncode, out, err)
