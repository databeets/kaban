import pytest

from kaban_client.lanes import normalise_lane


@pytest.mark.parametrize(
    "given", ["needs_input", "Needs input", "NEEDS-INPUT", "Needs_Input"]
)
def test_spellings_of_needs_input(given: str) -> None:
    assert normalise_lane(given) == "needs-input"


def test_a_slug_is_unchanged() -> None:
    assert normalise_lane("propose") == "propose"


def test_a_name_that_is_no_lane_is_left_for_the_server() -> None:
    assert normalise_lane("done") == "done"
