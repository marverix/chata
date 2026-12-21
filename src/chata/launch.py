"""How the app starts its own child processes (server, downloader, restart).

From source that is `python -m chata.server`. In a frozen build (PyInstaller) `sys.executable` is the
application itself, not Python, so a child is started as `chata --chata-module chata.server ...` and
`main()` runs the module. Pure logic (no Qt), so it can be tested.
"""
import os
import runpy
import sys

RUN_FLAG = "--chata-module"


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def command(module: str, args: list[str] | tuple[str, ...] = ()) -> tuple[str, list[str]]:
    """(program, arguments) that run `module` as a child process."""
    if frozen():
        return sys.executable, [RUN_FLAG, module, *args]
    return sys.executable, ["-m", module, *args]


def restart_command() -> tuple[str, list[str]]:
    return (sys.executable, []) if frozen() else (sys.executable, ["-m", "chata"])


def run_module_if_requested(argv: list[str]) -> bool:
    """Handle `--chata-module NAME ARGS...`; True if it ran (the caller must then exit)."""
    if len(argv) < 3 or argv[1] != RUN_FLAG:
        return False
    module = argv[2]
    _restore_std_streams()
    sys.argv = [module, *argv[3:]]
    runpy.run_module(module, run_name="__main__", alter_sys=True)
    return True


def _restore_std_streams() -> None:
    """A windowed Windows build has no stdout/stderr; a child needs them to talk to its parent."""
    for fd, name, mode in ((1, "stdout", "w"), (2, "stderr", "w")):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, os.fdopen(fd, mode, buffering=1, encoding="utf-8", closefd=False))
            except OSError:
                setattr(sys, name, open(os.devnull, mode, encoding="utf-8"))
