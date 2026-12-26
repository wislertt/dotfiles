# A step bakefile renames makes `bake setup-dev` exit 2

Label: Automated checks

`src/python/commands/setup_update.py` removes bakelib steps by name, and no check here runs against a bakefile pre-release. Possible fix: remove only the names present, with a warning.

Seen: 2026-12-24
