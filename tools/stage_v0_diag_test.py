"""Create a new host test workspace using the pinned GE-155 diagnostic installer."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from make_v0_custom_remixes import generate

PIN = "1c019d20d745ae097a40ecd0c57f51871cbfceaf"


def stage(installer, destination):
    installer = installer.resolve()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=installer, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--", "tools"], cwd=installer)
    if head != PIN or dirty:
        raise ValueError("A clean GE-155 tools checkout at " + PIN + " is required")
    destination = destination.resolve()
    destination.mkdir()
    sd = destination / "sd"
    sd.mkdir()
    packages = generate(destination / "packages")
    command = [sys.executable, "-B", str(installer / "tools/groove_install.py"), "--json", "diag-install"]
    command.extend(str(packages / f"Custom-Remix-{slot}.groove") for slot in "AB")
    output = subprocess.check_output(command + ["--sd", str(sd), "--inventory-dir",
                                      str(destination / "inventory")], text=True)
    return json.loads(output)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("installer", type=Path)
    p.add_argument("new_workspace", type=Path)
    args = p.parse_args()
    print(json.dumps(stage(args.installer, args.new_workspace), indent=2))
