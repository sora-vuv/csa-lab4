import pytest

from translator import parse


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ("(", "unclosed list"),
        (")", "unexpected"),
        ('"oops', "bad token"),
    ],
)
def test_invalid_source(bad: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse(bad)
