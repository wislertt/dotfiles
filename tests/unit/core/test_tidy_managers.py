from src.python.core import tidy


def test_uv_tools_names_each_tool_and_skips_its_binaries() -> None:
    listing = "keyring v25.7.0\n- keyring\nruff v0.9.0\n- ruff\n"
    assert tidy.uv_tools(listing) == ["keyring", "ruff"]


def test_uv_tools_drops_color_codes() -> None:
    listing = "\x1b[1mkeyring v25.7.0\x1b[0m\n- keyring\n"
    assert tidy.uv_tools(listing) == ["keyring"]
