"""Parse de custo."""

import pytest

from app.services.components import parse_optional_cost


def test_parse_optional_cost_br():
    assert parse_optional_cost("1.500,50") == 1500.50
    assert parse_optional_cost("R$ 200,00") == 200.0
    assert parse_optional_cost("") is None
    assert parse_optional_cost("99.9") == 99.9


def test_parse_optional_cost_invalid():
    with pytest.raises(ValueError):
        parse_optional_cost("abc")
    with pytest.raises(ValueError):
        parse_optional_cost("-1")
