"""Audit the same posed geometry used by the WebGL player, without a GPU."""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monobow.studio import add_selection, montage, render_reference  # noqa: E402


def audit(folder, trials=None, mode=None):
    with TemporaryDirectory() as name:
        if folder is None:
            folder = Path(name)
            render_reference(folder, trials, mode)
        data, _ = montage(folder, trials, mode)
        del data["pcm"]
        edit = Path(name) / "edit.json"
        edit.write_text(json.dumps(data), encoding="utf8")
        return subprocess.run(
            ["node", str(Path(__file__).with_suffix(".cjs")), str(edit)],
            capture_output=True,
            text=True,
        )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folder", type=Path, nargs="?")
    add_selection(ap)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    proc = audit(args.folder, args.trials, args.mode)
    print(proc.stdout, end="")
    if proc.returncode:
        sys.exit(proc.stderr[-1500:] or "mesh check failed")
    if args.out:
        args.out.write_text(proc.stdout, encoding="utf8")
