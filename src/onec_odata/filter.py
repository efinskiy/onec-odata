"""A composable ``$filter`` expression builder for 1C OData.

The 1C filter language (documentation section 17.4.5) is OData v3 with a 1C
flavour: typed literals, ``cast()``/``isof()`` for composite (multi-type)
attributes, and ``any``/``all`` lambda functions over tabular sections.

This module models a filter as a tree of :class:`Expression` objects that
render themselves to the exact string 1C expects. Two entry points are
provided:

* :data:`F` -- a field factory for a fluent style::

      F("Цена") > 1000 & F.startswith("Производитель", "ООО")

* the standalone helper functions (:func:`and_`, :func:`or_`, :func:`not_`,
  :func:`cast`, :func:`isof`, the string/date functions) for an explicit style.

Operator precedence is handled by 1C; we parenthesise composite boolean nodes
so the emitted expression is always unambiguous.
"""

from __future__ import annotations

from typing import Any

from .types import format_literal

__all__ = [
    "Expression",
    "Field",
    "F",
    "raw",
    "and_",
    "or_",
    "not_",
    "cast",
    "isof",
    "concat",
    "substring",
    "substringof",
    "startswith",
    "endswith",
    "like",
    "year",
    "month",
    "day",
    "hour",
    "minute",
    "second",
    "round_",
]


class Expression:
    """Base class for anything that can render itself into a ``$filter`` string."""

    def render(self) -> str:  # pragma: no cover - abstract
        raise NotImplementedError

    def __str__(self) -> str:
        return self.render()

    # Boolean composition via Python operators.
    def __and__(self, other: Expression) -> Expression:
        return BinaryOp("and", self, other)

    def __or__(self, other: Expression) -> Expression:
        return BinaryOp("or", self, other)

    def __invert__(self) -> Expression:
        return Not(self)


class _Raw(Expression):
    """An escape hatch: an already-formed filter fragment."""

    def __init__(self, text: str) -> None:
        self._text = text

    def render(self) -> str:
        return self._text


def raw(text: str) -> Expression:
    """Wrap a pre-built filter fragment verbatim."""
    return _Raw(text)


class _Operand(Expression):
    """A leaf that is either a field reference or a literal value."""


class Field(_Operand):
    """A reference to an entity property, usable in comparisons and functions.

    Navigation through related entities uses ``/``::

        F("Контрагент/ИНН")            # explicit
        F("Контрагент").nav("ИНН")     # fluent
    """

    def __init__(self, name: str) -> None:
        self.name = name

    def render(self) -> str:
        return self.name

    def nav(self, *segments: str) -> Field:
        """Navigate to a child property: ``F('Контрагент').nav('ИНН')``."""
        return Field("/".join((self.name, *segments)))

    # -- comparison operators ---------------------------------------------
    def __eq__(self, other: Any) -> Expression:  # type: ignore[override]
        return Compare("eq", self, other)

    def __ne__(self, other: Any) -> Expression:  # type: ignore[override]
        return Compare("ne", self, other)

    def __gt__(self, other: Any) -> Expression:
        return Compare("gt", self, other)

    def __ge__(self, other: Any) -> Expression:
        return Compare("ge", self, other)

    def __lt__(self, other: Any) -> Expression:
        return Compare("lt", self, other)

    def __le__(self, other: Any) -> Expression:
        return Compare("le", self, other)

    # -- explicit comparison aliases (readable & chainable) ----------------
    def eq(self, value: Any) -> Expression:
        return Compare("eq", self, value)

    def ne(self, value: Any) -> Expression:
        return Compare("ne", self, value)

    def gt(self, value: Any) -> Expression:
        return Compare("gt", self, value)

    def ge(self, value: Any) -> Expression:
        return Compare("ge", self, value)

    def lt(self, value: Any) -> Expression:
        return Compare("lt", self, value)

    def le(self, value: Any) -> Expression:
        return Compare("le", self, value)

    def in_(self, values: Any) -> Expression:
        """Match any of *values* (expanded to an ``or`` chain)."""
        items = list(values)
        if not items:
            return raw("false")
        expr: Expression = Compare("eq", self, items[0])
        for item in items[1:]:
            expr = BinaryOp("or", expr, Compare("eq", self, item))
        return expr

    # -- arithmetic (for filters like `Цена add 5 gt 10`) -----------------
    def __add__(self, other: Any) -> _Arith:
        return _Arith("add", self, other)

    def __sub__(self, other: Any) -> _Arith:
        return _Arith("sub", self, other)

    def __mul__(self, other: Any) -> _Arith:
        return _Arith("mul", self, other)

    def __truediv__(self, other: Any) -> _Arith:
        return _Arith("div", self, other)

    # -- lambda functions over a collection (tabular section) -------------
    def any(self, predicate: LambdaPredicate | None = None, var: str = "d") -> Expression:
        return Lambda("any", self, predicate, var)

    def all(self, predicate: LambdaPredicate, var: str = "d") -> Expression:
        return Lambda("all", self, predicate, var)


LambdaPredicate = Any  # callable taking a Field (the lambda var) -> Expression


class _Literal(_Operand):
    def __init__(self, value: Any) -> None:
        self.value = value

    def render(self) -> str:
        return format_literal(self.value)


def _as_operand(value: Any) -> Expression:
    if isinstance(value, Expression):
        return value
    return _Literal(value)


class _Arith(Expression):
    def __init__(self, op: str, left: Any, right: Any) -> None:
        self.op = op
        self.left = _as_operand(left)
        self.right = _as_operand(right)

    def render(self) -> str:
        return f"{self.left.render()} {self.op} {self.right.render()}"

    # Arithmetic results participate in comparisons.
    def _cmp(self, op: str, other: Any) -> Expression:
        return _RawCompare(op, self, other)

    def __gt__(self, other: Any) -> Expression:
        return self._cmp("gt", other)

    def __ge__(self, other: Any) -> Expression:
        return self._cmp("ge", other)

    def __lt__(self, other: Any) -> Expression:
        return self._cmp("lt", other)

    def __le__(self, other: Any) -> Expression:
        return self._cmp("le", other)

    def __eq__(self, other: Any) -> Expression:  # type: ignore[override]
        return self._cmp("eq", other)

    def __ne__(self, other: Any) -> Expression:  # type: ignore[override]
        return self._cmp("ne", other)


class Compare(Expression):
    """A binary comparison ``<field> <op> <literal>``."""

    def __init__(self, op: str, left: Expression, right: Any) -> None:
        self.op = op
        self.left = left
        self.right = _as_operand(right)

    def render(self) -> str:
        return f"{self.left.render()} {self.op} {self.right.render()}"


class _RawCompare(Compare):
    """Comparison where the left side is an arbitrary expression (e.g. arithmetic)."""

    def render(self) -> str:
        left = self.left.render()
        if isinstance(self.left, _Arith):
            left = f"({left})"
        return f"{left} {self.op} {self.right.render()}"


class BinaryOp(Expression):
    """A boolean ``and`` / ``or`` node; parenthesised for safety."""

    def __init__(self, op: str, left: Expression, right: Expression) -> None:
        self.op = op
        self.left = left
        self.right = right

    def render(self) -> str:
        return f"({self.left.render()} {self.op} {self.right.render()})"


class Not(Expression):
    def __init__(self, operand: Expression) -> None:
        self.operand = operand

    def render(self) -> str:
        return f"not ({self.operand.render()})"


class FunctionCall(Expression):
    """A scalar function call such as ``startswith(...)`` or ``cast(...)``."""

    def __init__(self, name: str, *args: Any) -> None:
        self.name = name
        self.args = args

    def render(self) -> str:
        rendered = ", ".join(_render_arg(arg) for arg in self.args)
        return f"{self.name}({rendered})"

    # Functions that yield comparable values can be compared directly.
    def __eq__(self, other: Any) -> Expression:  # type: ignore[override]
        return Compare("eq", self, other)

    def __ne__(self, other: Any) -> Expression:  # type: ignore[override]
        return Compare("ne", self, other)

    def __gt__(self, other: Any) -> Expression:
        return Compare("gt", self, other)

    def __ge__(self, other: Any) -> Expression:
        return Compare("ge", self, other)

    def __lt__(self, other: Any) -> Expression:
        return Compare("lt", self, other)

    def __le__(self, other: Any) -> Expression:
        return Compare("le", self, other)


def _render_arg(arg: Any) -> str:
    if isinstance(arg, Expression):
        return arg.render()
    return format_literal(arg)


class Lambda(Expression):
    """An ``any``/``all`` lambda over a collection-valued navigation."""

    def __init__(
        self,
        op: str,
        collection: Field,
        predicate: LambdaPredicate | None,
        var: str,
    ) -> None:
        self.op = op
        self.collection = collection
        self.predicate = predicate
        self.var = var

    def render(self) -> str:
        if self.predicate is None:
            return f"{self.collection.render()}/{self.op}()"
        var_field = Field(self.var)
        body = self.predicate(var_field)
        if not isinstance(body, Expression):  # pragma: no cover - defensive
            raise TypeError("Lambda predicate must return a filter Expression")
        return f"{self.collection.render()}/{self.op}({self.var}: {body.render()})"


# --------------------------------------------------------------------------
# Field factory ``F``
# --------------------------------------------------------------------------


class _FieldFactory:
    """Callable field factory that also exposes the function helpers.

    ``F("Цена")`` builds a :class:`Field`; ``F.startswith(...)`` and friends
    build the corresponding function call.
    """

    def __call__(self, name: str) -> Field:
        return Field(name)

    startswith = staticmethod(lambda field, value: startswith(field, value))
    endswith = staticmethod(lambda field, value: endswith(field, value))
    substringof = staticmethod(lambda needle, field: substringof(needle, field))
    like = staticmethod(lambda field, template: like(field, template))


F = _FieldFactory()


# --------------------------------------------------------------------------
# Standalone combinators & functions
# --------------------------------------------------------------------------


def and_(*expressions: Expression) -> Expression:
    if not expressions:
        raise ValueError("and_() requires at least one expression")
    result = expressions[0]
    for expr in expressions[1:]:
        result = BinaryOp("and", result, expr)
    return result


def or_(*expressions: Expression) -> Expression:
    if not expressions:
        raise ValueError("or_() requires at least one expression")
    result = expressions[0]
    for expr in expressions[1:]:
        result = BinaryOp("or", result, expr)
    return result


def not_(expression: Expression) -> Expression:
    return Not(expression)


def _field(value: Any) -> Expression:
    """Coerce a *subject* argument: a bare ``str`` becomes a property reference.

    Used for the first argument of field-oriented functions (``startswith``,
    ``cast``, ``year``, ...). Expressions pass through; non-strings become
    literals.
    """
    if isinstance(value, Expression):
        return value
    if isinstance(value, str):
        return Field(value)
    return _Literal(value)


def _value(value: Any) -> Expression:
    """Coerce a *value* argument: a bare ``str`` becomes a quoted literal.

    Used for the comparison/value arguments of functions (e.g. the prefix in
    ``startswith(field, 'ООО')``). Pass an explicit :class:`Field`/``F(...)``
    when the argument should be another property instead of a literal.
    """
    if isinstance(value, Expression):
        return value
    return _Literal(value)


def cast(expr: Any, type_name: str) -> FunctionCall:
    """``cast(expr, 'type')`` -- convert / type-test a composite attribute."""
    return FunctionCall("cast", _field(expr), type_name)


def isof(expr: Any, type_name: str) -> FunctionCall:
    """``isof(expr, 'type')`` -- test the runtime type of a composite attribute."""
    return FunctionCall("isof", _field(expr), type_name)


def concat(a: Any, b: Any) -> FunctionCall:
    """``concat(a, b)`` -- use ``F("...")`` for property operands; bare strings
    are treated as literals."""
    return FunctionCall("concat", _value(a), _value(b))


def substring(value: Any, start: int, length: int | None = None) -> FunctionCall:
    if length is None:
        return FunctionCall("substring", _field(value), start)
    return FunctionCall("substring", _field(value), start, length)


def substringof(needle: Any, field: Any) -> Expression:
    return Compare("eq", FunctionCall("substringof", _value(needle), _field(field)), True)


def startswith(field: Any, prefix: Any) -> Expression:
    return Compare("eq", FunctionCall("startswith", _field(field), _value(prefix)), True)


def endswith(field: Any, suffix: Any) -> Expression:
    return Compare("eq", FunctionCall("endswith", _field(field), _value(suffix)), True)


def like(field: Any, template: str) -> Expression:
    return Compare("eq", FunctionCall("like", _field(field), template), True)


def _date_fn(name: str, field: Any) -> FunctionCall:
    return FunctionCall(name, _field(field))


def year(field: Any) -> FunctionCall:
    return _date_fn("year", field)


def month(field: Any) -> FunctionCall:
    return _date_fn("month", field)


def day(field: Any) -> FunctionCall:
    return _date_fn("day", field)


def hour(field: Any) -> FunctionCall:
    return _date_fn("hour", field)


def minute(field: Any) -> FunctionCall:
    return _date_fn("minute", field)


def second(field: Any) -> FunctionCall:
    return _date_fn("second", field)


def round_(field: Any) -> FunctionCall:
    return FunctionCall("round", _field(field))
