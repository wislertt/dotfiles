import importlib.util
from pathlib import Path

from src.python.commands.public_skills import PublicSkillsMixin

PRIVATE_MODULE = Path("private/src/python/global_skills.py")


def private_or_public_skills_mixin(root: Path) -> type[PublicSkillsMixin]:
    """The private companion's `PrivateSkillsMixin`, which extends the public one, or the public one alone."""
    path = root / PRIVATE_MODULE
    spec = importlib.util.spec_from_file_location("dotfiles_private_skills", path)
    if not path.is_file() or spec is None or spec.loader is None:
        return PublicSkillsMixin
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.PrivateSkillsMixin
