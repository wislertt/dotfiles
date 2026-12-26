# Unit tests reach the real skill folders unless each fixture patches them

Label: Automated checks

`test_dotfiles_readiness.py` read Own skills from the real `~/.agents/skills`, and any test running Apply or Tidy must patch `_placement_manifest`. Possible fix: an autouse default in `tests/unit/conftest.py`.

Seen: 2026-12-20
Seen: 2026-12-20
