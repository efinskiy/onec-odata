"""Fluent query-option builder for 1C OData collection requests.

Assembles the ``$filter``, ``$select``, ``$expand``, ``$orderby``, ``$top``,
``$skip``, ``$inlinecount`` and 1C-specific ``allowedOnly`` options (sections
17.4.5 / 17.4.6 / 17.4.8). Every method returns ``self`` so calls chain::

    Query()
        .filter(F("Цена") > 1000)
        .select("Ref_Key", "Code", "Description")
        .expand("Поставщик")
        .order_by("Description")
        .top(50)

The builder is immutable-friendly: :meth:`copy` returns an independent clone.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .filter import Expression

__all__ = ["Query", "Order"]


class Order:
    """An ``$orderby`` term with an explicit direction."""

    def __init__(self, field: str, descending: bool = False) -> None:
        self.field = field
        self.descending = descending

    def render(self) -> str:
        return f"{self.field} desc" if self.descending else f"{self.field} asc"


class Query:
    def __init__(self) -> None:
        self._filter: Expression | str | None = None
        self._select: list[str] = []
        self._expand: list[str] = []
        self._orderby: list[Order] = []
        self._top: int | None = None
        self._skip: int | None = None
        self._inlinecount: bool = False
        self._allowed_only: bool = False
        self._extra: dict[str, str] = {}

    # -- construction ------------------------------------------------------

    def filter(self, expression: Expression | str) -> Query:
        """Set the ``$filter`` expression (replaces any previous filter)."""
        self._filter = expression
        return self

    def and_filter(self, expression: Expression | str) -> Query:
        """Combine with the existing filter using ``and``."""
        from .filter import BinaryOp, raw

        if self._filter is None:
            return self.filter(expression)
        left = self._filter if isinstance(self._filter, Expression) else raw(str(self._filter))
        right = expression if isinstance(expression, Expression) else raw(str(expression))
        self._filter = BinaryOp("and", left, right)
        return self

    def select(self, *fields: str) -> Query:
        self._select.extend(fields)
        return self

    def expand(self, *navigations: str) -> Query:
        self._expand.extend(navigations)
        return self

    def order_by(self, *fields: str) -> Query:
        """Add ascending order terms. Use :meth:`order_by_desc` for descending."""
        self._orderby.extend(Order(f) for f in fields)
        return self

    def order_by_desc(self, *fields: str) -> Query:
        self._orderby.extend(Order(f, descending=True) for f in fields)
        return self

    def top(self, n: int) -> Query:
        self._top = n
        return self

    def skip(self, n: int) -> Query:
        self._skip = n
        return self

    def with_count(self, enabled: bool = True) -> Query:
        """Request ``$inlinecount=allpages`` (total count alongside the page)."""
        self._inlinecount = enabled
        return self

    def allowed_only(self, enabled: bool = True) -> Query:
        """Request only records permitted by 1C row-level security."""
        self._allowed_only = enabled
        return self

    def param(self, name: str, value: Any) -> Query:
        """Set an arbitrary additional query parameter."""
        self._extra[name] = str(value)
        return self

    def copy(self) -> Query:
        clone = Query()
        clone._filter = self._filter
        clone._select = list(self._select)
        clone._expand = list(self._expand)
        clone._orderby = list(self._orderby)
        clone._top = self._top
        clone._skip = self._skip
        clone._inlinecount = self._inlinecount
        clone._allowed_only = self._allowed_only
        clone._extra = dict(self._extra)
        return clone

    # -- rendering ---------------------------------------------------------

    def to_params(self) -> dict[str, str]:
        """Render the query options to a ``dict`` of URL parameters.

        ``$format=json`` is *not* added here -- the client controls the format
        and metadata level via the ``Accept`` header.
        """
        params: dict[str, str] = {}
        if self._filter is not None:
            params["$filter"] = (
                self._filter.render()
                if isinstance(self._filter, Expression)
                else str(self._filter)
            )
        if self._select:
            params["$select"] = ",".join(self._select)
        if self._expand:
            params["$expand"] = ",".join(self._expand)
        if self._orderby:
            params["$orderby"] = ",".join(o.render() for o in self._orderby)
        if self._top is not None:
            params["$top"] = str(self._top)
        if self._skip is not None:
            params["$skip"] = str(self._skip)
        if self._inlinecount:
            params["$inlinecount"] = "allpages"
        if self._allowed_only:
            params["allowedOnly"] = "true"
        params.update(self._extra)
        return params

    @classmethod
    def ensure(cls, value: Query | Mapping[str, Any] | None) -> Query:
        """Coerce ``None`` / a mapping / a Query into a Query instance."""
        if value is None:
            return cls()
        if isinstance(value, Query):
            return value
        query = cls()
        for key, val in value.items():  # type: ignore[union-attr]
            query.param(key, val)
        return query
