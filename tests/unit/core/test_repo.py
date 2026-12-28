from pathlib import Path

import pytest

from src.python.core import repo


@pytest.mark.parametrize(
    ("path_line", "missing"),
    [
        ("\tpath = private", True),
        ("path=private  ", True),
        ("\tpath = private-notes", False),
        ("\tpath = vendor/private", False),
        ("\tpath = vendor private", False),
        ("\t# path = private", False),
        ("\turl = private", False),
    ],
)
def test_only_a_submodule_at_private_makes_private_missing(
    fake_repo: Path, path_line: str, missing: bool
) -> None:
    (fake_repo / ".gitmodules").write_text(
        f'[submodule "x"]\n{path_line}\n\tbranch = main\n'
    )
    assert repo.private_is_missing() is missing
