"""OData v3 literal formatting and value conversion for 1C:Enterprise.

The single most common reason generic OData libraries fail against 1C is the
literal syntax. 1C speaks **OData version 3**, where typed values in URLs are
written with a type prefix::

    guid'8d04ce3c-6360-11e9-dd92-fa163e8ba11d'
    datetime'1945-05-09T06:00:00'

(OData v4 dropped these prefixes, which is what most modern libraries emit.)

This module centralises every literal/value rule so the rest of the library
never hand-rolls a GUID or date string.
"""

from __future__ import annotations

import datetime as _dt
import uuid
from decimal import Decimal
from typing import Any

__all__ = [
    "Guid",
    "format_literal",
    "format_guid",
    "format_datetime",
    "format_string",
    "to_json_value",
    "parse_datetime",
    "NULL_GUID",
]

NULL_GUID = "00000000-0000-0000-0000-000000000000"

# 1C dates have no timezone and second resolution.
_DATETIME_FMT = "%Y-%m-%dT%H:%M:%S"


class Guid:
    """A 1C reference / ``УникальныйИдентификатор`` value (``Edm.Guid``).

    Wrapping GUIDs in a dedicated type lets the filter builder and key
    formatter emit the correct ``guid'...'`` literal automatically, instead of
    treating the value as a plain string.
    """

    __slots__ = ("_value",)

    _value: str

    def __init__(self, value: str | uuid.UUID | Guid) -> None:
        if isinstance(value, Guid):
            self._value = value._value
        elif isinstance(value, uuid.UUID):
            self._value = str(value)
        else:
            # Validate while preserving the canonical lower-case form.
            self._value = str(uuid.UUID(str(value)))

    @property
    def value(self) -> str:
        return self._value

    def __str__(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return f"Guid('{self._value}')"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Guid):
            return self._value == other._value
        if isinstance(other, (str, uuid.UUID)):
            try:
                return self._value == str(uuid.UUID(str(other)))
            except (ValueError, AttributeError):
                return False
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self._value)

    @classmethod
    def empty(cls) -> Guid:
        """The all-zero GUID 1C uses for an empty reference."""
        return cls(NULL_GUID)

    @property
    def is_empty(self) -> bool:
        return self._value == NULL_GUID


def format_guid(value: str | uuid.UUID | Guid) -> str:
    """Render a GUID as the OData v3 literal ``guid'...'``."""
    return f"guid'{Guid(value).value}'"


def format_datetime(value: _dt.datetime | _dt.date | str) -> str:
    """Render a date/datetime as the OData v3 literal ``datetime'...'``."""
    if isinstance(value, str):
        # Trust a caller-supplied string but normalise the literal wrapper.
        inner = value
    elif isinstance(value, _dt.datetime):
        inner = value.strftime(_DATETIME_FMT)
    elif isinstance(value, _dt.date):
        inner = _dt.datetime(value.year, value.month, value.day).strftime(_DATETIME_FMT)
    else:  # pragma: no cover - defensive
        raise TypeError(f"Unsupported datetime value: {value!r}")
    return f"datetime'{inner}'"


def format_string(value: str) -> str:
    """Render a string as an OData literal, escaping embedded single quotes."""
    return "'" + value.replace("'", "''") + "'"


def format_literal(value: Any) -> str:
    """Render an arbitrary Python value as an OData v3 URL literal.

    Used by the filter builder and key formatter. ``None`` becomes ``null``;
    booleans become ``true``/``false``; GUIDs and dates get their typed
    prefixes; numbers are emitted bare; everything else is quoted as a string.
    """
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Guid):
        return format_guid(value)
    if isinstance(value, uuid.UUID):
        return format_guid(value)
    if isinstance(value, _dt.datetime):
        return format_datetime(value)
    if isinstance(value, _dt.date):
        return format_datetime(value)
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if isinstance(value, str):
        return format_string(value)
    raise TypeError(f"Cannot render value of type {type(value).__name__} as an OData literal")


def to_json_value(value: Any) -> Any:
    """Convert a Python value into its 1C JSON-body representation.

    JSON bodies (used for POST/PATCH/PUT) do not use the ``guid'...'`` /
    ``datetime'...'`` wrappers -- GUIDs and dates are plain strings there.
    """
    if isinstance(value, Guid):
        return value.value
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, _dt.datetime):
        return value.strftime(_DATETIME_FMT)
    if isinstance(value, _dt.date):
        return _dt.datetime(value.year, value.month, value.day).strftime(_DATETIME_FMT)
    if isinstance(value, Decimal):
        return float(value)
    return value


def parse_datetime(value: str) -> _dt.datetime:
    """Parse a 1C JSON datetime string (``yyyy-mm-ddThh:mm:ss``)."""
    # Tolerate a trailing fractional part or 'Z' that some configurations add.
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1]
    if "." in text:
        text = text.split(".", 1)[0]
    return _dt.datetime.strptime(text, _DATETIME_FMT)
