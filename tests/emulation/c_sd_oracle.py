"""Filesystem policy for the volatile C scenario. All paths are exact."""
from pathlib import Path

DIRECTORIES = frozenset(("ht3sd:/groove-diag", "ht3sd:/groove-diag/log",
                         "ht3sd:/groove-diag/save"))
LOG = "ht3sd:/groove-diag/log/ht3.log"


def validate(mutations, mkdir_results, root):
    attempts = [(phase, path) for phase, op, path in mutations if op == "mkdir"]
    assert attempts == [(phase, path) for phase, path, result in mkdir_results], "missing mkdir result"
    for phase, path, result in mkdir_results:
        assert phase == "mapInit" and path in DIRECTORIES, (phase, path)
        assert result in (0, 0x402), ("mkdir failed", path, result)
        directory = Path(root)/path.removeprefix("ht3sd:/")
        assert directory.is_dir() and not directory.is_symlink(), ("not a directory", path)
    for phase, op, path in mutations:
        if op == "mkdir":
            continue  # Validated with its result above.
        assert path == LOG and op in ("create", "write", "flush"), (phase, op, path)
    for name in ("save", "custom-saves"):
        directory = Path(root)/"groove-diag"/name
        if directory.exists() or directory.is_symlink():
            assert directory.is_dir() and not directory.is_symlink(), ("unsafe save directory", name)
            assert not any(directory.iterdir()), ("save is not empty", name)
