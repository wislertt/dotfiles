import os
import subprocess
from pathlib import Path

from src.python.core import repo


def test_a_missing_secret_names_the_folder_where_bakes_advice_works(
    tmp_path: Path,
) -> None:
    bake = tmp_path / "bake"
    bake.write_text(
        "#!/bin/sh\necho 'Run `bake setup-fnox` to store it.' >&2\nexit 1\n"
    )
    bake.chmod(0o755)

    done = subprocess.run(
        [repo.ROOT / "src" / "bin" / "claude-glm"],
        cwd=tmp_path,
        env={"PATH": f"{tmp_path}{os.pathsep}/usr/bin{os.pathsep}/bin"},
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 1
    assert "Run `bake setup-fnox` to store it." in done.stderr
    assert f"Run the `bake` commands named above in {repo.ROOT}" in done.stderr
