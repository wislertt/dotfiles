import ast
from pathlib import Path

from src.python.commands.poc import repo_skills

# it moves to bakelib with the shared skills core, so it may import nothing else of dotfiles
PORTABLE = {"src.python.core.skills", "src.python.core.poc.repo_skills"}


def _first_party_imports(path: Path) -> set[str]:
    imported: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("src"):
            imported |= {f"{node.module}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.Import):
            imported |= {a.name for a in node.names if a.name.startswith("src")}
    return imported


def test_the_repo_skills_mixin_depends_only_on_the_shared_skills_core() -> None:
    core = Path(repo_skills.__file__).parents[2] / "core"
    assert _first_party_imports(Path(repo_skills.__file__)) <= PORTABLE
    assert _first_party_imports(core / "poc" / "repo_skills.py") <= PORTABLE
    assert _first_party_imports(core / "skills.py") <= PORTABLE
