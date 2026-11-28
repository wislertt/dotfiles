from pathlib import Path

from src.python.core import dotfile_entries


def test_an_fnox_entry_writes_a_secret(tmp_path: Path) -> None:
    (tmp_path / "mise.toml").write_text(
        '[dotfiles."~/.netrc"]\nmode = "fnox"\nsource = "src/lib/netrc"\n'
    )
    assert dotfile_entries.secret_writers(tmp_path) == ["mise.toml: ~/.netrc"]


def test_a_template_that_calls_secret_writes_a_secret(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "npmrc").write_text('token={{ secret(name="NPM") }}\n')
    (tmp_path / "src" / "gitconfig").write_text("name={{ env.USER }}\n")
    (tmp_path / "mise.private.toml").write_text(
        '[dotfiles."~/.npmrc"]\nmode = "template"\nsource = "src/npmrc"\n'
        '[dotfiles."~/.gitconfig"]\nmode = "template"\nsource = "src/gitconfig"\n'
    )
    assert dotfile_entries.secret_writers(tmp_path) == ["mise.private.toml: ~/.npmrc"]


def test_links_and_merges_write_no_secret(tmp_path: Path) -> None:
    (tmp_path / "mise.toml").write_text(
        '[dotfiles."~/.config/bake"]\nmode = "symlink"\nsource = "."\n'
        '[dotfiles."~/.claude/settings.json/enforced"]\nsource = "a.json"\nmerge = true\n'
    )
    assert dotfile_entries.secret_writers(tmp_path) == []


def test_a_tera_merge_that_calls_secret_writes_a_secret(tmp_path: Path) -> None:
    (tmp_path / "token.json.tera").write_text('{"token": "{{ secret(name="T") }}"}\n')
    (tmp_path / "levels.json.tera").write_text('{{ read_file(path="x") }}\n')
    (tmp_path / "mise.toml").write_text(
        '[dotfiles."~/.app.json/token"]\nmerge = true\n'
        'source = "token.json.tera"\ntemplate = "tera"\n'
        '[dotfiles."~/.app.json/levels"]\nmerge = true\n'
        'source = "levels.json.tera"\ntemplate = "tera"\n'
    )
    assert dotfile_entries.secret_writers(tmp_path) == ["mise.toml: ~/.app.json/token"]


def test_a_merge_source_that_sets_skill_overrides_is_hand_written(
    tmp_path: Path,
) -> None:
    (tmp_path / "set.json").write_text('{"skillOverrides": {"tdd": "off"}}\n')
    (tmp_path / "other.json").write_text('{"model": "opus"}\n')
    (tmp_path / "plain.json").write_text('{"skillOverrides": {}}\n')
    (tmp_path / "mise.toml").write_text(
        '[dotfiles."~/.claude/settings.json/a"]\nmerge = true\nsource = "set.json"\n'
        '[dotfiles."~/.claude/settings.json/b"]\nmerge = true\nsource = "other.json"\n'
        '[dotfiles."~/.claude/plain.json"]\nsource = "plain.json"\n'
    )
    assert dotfile_entries.hand_written_skill_overrides(tmp_path) == ["set.json"]
