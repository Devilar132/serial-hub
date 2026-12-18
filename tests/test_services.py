"""Serviços puros (SN, parsing)."""

from app.models import ComponentKind
from app.services.serial_number import generate_serial, parse_serial_list, serial_length_for


def test_parse_serial_list():
    assert parse_serial_list("A\nB, C") == ["A", "B", "C"]
    assert parse_serial_list("") == []
    assert parse_serial_list("  x  ") == ["x"]


def test_serial_lengths():
    assert serial_length_for(ComponentKind.HARDWARE) == 7
    assert serial_length_for(ComponentKind.SOFTWARE) == 10


def test_generate_serial_unique(db_session):
    hw = generate_serial(db_session, kind=ComponentKind.HARDWARE)
    sw = generate_serial(db_session, kind=ComponentKind.SOFTWARE)
    assert hw != sw
    assert len(hw) == 7
    assert len(sw) == 10
    assert hw.isalnum()
    assert sw.isalnum()
