import datetime as dt
import uuid

import pytest

from onec_odata.types import (
    Guid,
    format_datetime,
    format_guid,
    format_literal,
    format_string,
    parse_datetime,
    to_json_value,
)


def test_guid_literal():
    g = "8d04ce3c-6360-11e9-dd92-fa163e8ba11d"
    assert format_guid(g) == f"guid'{g}'"
    assert format_guid(Guid(g)) == f"guid'{g}'"
    assert format_guid(uuid.UUID(g)) == f"guid'{g}'"


def test_guid_validation_and_equality():
    g = Guid("8d04ce3c-6360-11e9-dd92-fa163e8ba11d")
    assert g == "8D04CE3C-6360-11E9-DD92-FA163E8BA11D"  # case-insensitive
    assert g == uuid.UUID("8d04ce3c-6360-11e9-dd92-fa163e8ba11d")
    assert Guid.empty().is_empty
    with pytest.raises(ValueError):
        Guid("not-a-guid")


def test_datetime_literal():
    assert format_datetime(dt.datetime(1945, 5, 9, 6, 0, 0)) == "datetime'1945-05-09T06:00:00'"
    assert format_datetime(dt.date(2014, 1, 1)) == "datetime'2014-01-01T00:00:00'"


def test_string_literal_escapes_quotes():
    assert format_string("Главный") == "'Главный'"
    assert format_string("O'Brien") == "'O''Brien'"


def test_format_literal_dispatch():
    assert format_literal(None) == "null"
    assert format_literal(True) == "true"
    assert format_literal(False) == "false"
    assert format_literal(10) == "10"
    assert format_literal(3.5) == "3.5"
    assert format_literal("Молоко") == "'Молоко'"
    assert format_literal(Guid("8d04ce3c-6360-11e9-dd92-fa163e8ba11d")).startswith("guid'")


def test_to_json_value():
    g = Guid("8d04ce3c-6360-11e9-dd92-fa163e8ba11d")
    assert to_json_value(g) == "8d04ce3c-6360-11e9-dd92-fa163e8ba11d"
    assert to_json_value(dt.datetime(2015, 1, 1, 12, 1, 7)) == "2015-01-01T12:01:07"
    assert to_json_value("plain") == "plain"


def test_parse_datetime_tolerant():
    assert parse_datetime("2015-01-01T12:01:07") == dt.datetime(2015, 1, 1, 12, 1, 7)
    assert parse_datetime("2015-01-01T12:01:07Z") == dt.datetime(2015, 1, 1, 12, 1, 7)
    assert parse_datetime("2015-01-01T12:01:07.500") == dt.datetime(2015, 1, 1, 12, 1, 7)
