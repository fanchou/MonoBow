"""Run a renderer check with its original working directory and JSON on stdin."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


def run_node(source, payload, *, cwd=None):
    # Windows limits command lines to 32 KiB. Keep require() relative to cwd
    # just like node -e, and pass the much longer viewer source via a file.
    with TemporaryDirectory() as temp:
        script = Path(temp).resolve() / "check.js"
        script.write_text(source, encoding="utf-8")
        subprocess.run(
            [
                "node",
                "-e",
                "eval(require('fs').readFileSync(process.argv[1],'utf8'))",
                str(script),
            ],
            cwd=cwd,
            input=payload,
            encoding="utf-8",
            check=True,
        )
