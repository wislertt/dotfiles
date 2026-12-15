from src.python.core import sync


def test_the_working_branch_is_named_for_the_machine_tag() -> None:
    assert sync.working_branch("a1b2c3") == "working-a1b2c3"
