"""Lightweight wrappers over the JSON payloads returned by 1C.

These are deliberately thin: 1C entities have dynamic, Cyrillic, per-config
schemas, so a rigid generated model would be brittle. :class:`Entity` is a
``dict`` subclass with convenience accessors for the 1C-specific property
conventions (``_Key`` references, ``_Type`` dispatch, ``____Presentation``,
``DataVersion``), while still behaving like an ordinary mapping.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from .types import Guid

__all__ = ["Entity", "EntityList"]

# The presentation suffix uses *four* underscores (documentation 17.4.3).
PRESENTATION_SUFFIX = "____Presentation"


class Entity(dict):
    """A single 1C entity instance backed by its JSON object."""

    @property
    def ref_key(self) -> Guid | None:
        """The ``Ref_Key`` reference of this entity, as a :class:`Guid`."""
        value = self.get("Ref_Key")
        return Guid(value) if value else None

    @property
    def data_version(self) -> str | None:
        """The ``DataVersion`` token used for optimistic locking (If-Match)."""
        return self.get("DataVersion")

    @property
    def deletion_mark(self) -> bool:
        return bool(self.get("DeletionMark", False))

    def key(self, name: str) -> Guid | None:
        """Return the ``<name>_Key`` reference of a reference attribute."""
        value = self.get(f"{name}_Key")
        return Guid(value) if value else None

    def dispatch_type(self, name: str) -> str | None:
        """Return the ``<name>_Type`` dispatch value of a composite attribute.

        ``StandardODATA.Undefined`` means the composite value is unset; in that
        case the attribute value itself must be ignored (documentation 17.4.3).
        """
        return self.get(f"{name}_Type")

    def is_undefined(self, name: str) -> bool:
        """``True`` if composite attribute *name* holds ``Undefined``."""
        return self.dispatch_type(name) == "StandardODATA.Undefined"

    def presentation(self, name: str) -> str | None:
        """Return the ``<name>____Presentation`` of an attribute, if requested."""
        return self.get(f"{name}{PRESENTATION_SUFFIX}")

    @property
    def own_presentation(self) -> str | None:
        """The entity's own ``Presentation`` (when ``$select=...,Presentation``)."""
        return self.get("Presentation")


class EntityList(list):
    """A page of entities plus the optional ``odata.count`` total.

    Behaves like a ``list[Entity]``; ``total_count`` is populated when the
    request used ``$inlinecount=allpages``.
    """

    def __init__(self, items: list[Entity] | None = None, total_count: int | None = None) -> None:
        super().__init__(items or [])
        self.total_count: int | None = total_count

    def __iter__(self) -> Iterator[Entity]:  # typing aid
        return super().__iter__()

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> EntityList:
        """Build from a 1C JSON collection response (``{"value": [...]}``)."""
        raw_items = payload.get("value", [])
        items = [Entity(item) for item in raw_items]
        count = payload.get("odata.count") or payload.get("@odata.count")
        total = int(count) if count is not None else None
        return cls(items, total_count=total)
