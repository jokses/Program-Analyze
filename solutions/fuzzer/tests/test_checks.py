import pytest
from checks import split_and_domain


def test_split_and_domain_refuses_a_mix():
    row = {"split": "three-ranges", "domain": "sets"}
    assert split_and_domain([row, row]) == ("three-ranges", "sets")
    with pytest.raises(ValueError):
        split_and_domain([row, {"split": "boundary-ranges", "domain": "sets"}])
