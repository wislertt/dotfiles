from src.python import bakefile


def test_no_managed_file_is_detached(bakebook: bakefile.MyBakebook) -> None:
    files = bakebook._get_managed_files()
    assert [path for path, f in files.items() if f.detached] == []
