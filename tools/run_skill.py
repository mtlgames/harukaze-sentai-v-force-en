"""Run a skill script from any shell (cmd has no "$(...)"): python -X utf8 tools/run_skill.py emu.py ARGS..."""
import subprocess
import sys

from skill import SCRIPTS

if __name__ == "__main__":
    sys.exit(subprocess.run([sys.executable, "-X", "utf8", f"{SCRIPTS}/{sys.argv[1]}", *sys.argv[2:]]).returncode)
