"""Create and audit an actual bare Git tree with Windows-invalid names."""

import json
import subprocess
import tempfile
from pathlib import Path

from refport.core import make_report


def main():
    with tempfile.TemporaryDirectory(prefix="refport-demo-") as temp:
        repo = Path(temp) / "demo.git"
        subprocess.run(["git", "init", "--bare", "--quiet", str(repo)], check=True)
        blob = subprocess.check_output(
            ["git", "-C", str(repo), "hash-object", "-w", "--stdin"], input=b"demo\n"
        ).strip()
        listing = b"".join(
            b"100644 blob " + blob + b"\t" + name + b"\0"
            for name in (b"README.md", b"readme.md", b"NUL.txt")
        )
        tree = (
            subprocess.check_output(["git", "-C", str(repo), "mktree", "-z"], input=listing)
            .decode()
            .strip()
        )
        report = make_report(repo, tree, "portable", 80)
        if not {"name-collision", "windows-device"} <= {f["rule"] for f in report["findings"]}:
            raise RuntimeError("Demo did not detect the known Git tree problems")
        print(json.dumps(report, indent=2))
        print("Demo passed: inspected real Git objects; no problematic worktree was created.")


if __name__ == "__main__":
    main()
