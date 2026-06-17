"""Resource-name and key formatting for 1C OData URLs.

Covers the rules in documentation sections 17.4.4 (resource naming) and 17.4.8
(canonical instance URLs). The two tricky parts are:

* **Composite keys.** A single key value may be written bare --
  ``Catalog_Товары(guid'...')`` -- but multi-part keys must be written as
  ``Name=value`` pairs: ``InformationRegister_X(Period=datetime'...',
  Валюта_Key=guid'...')``.
* **Typed key literals.** Key values reuse the OData v3 literal syntax, so a
  GUID key becomes ``guid'...'`` and a date key ``datetime'...'``.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

from .types import format_literal

__all__ = ["ResourcePrefix", "resource_name", "format_key", "STANDARD_ODATA_PATH"]

STANDARD_ODATA_PATH = "odata/standard.odata"


class ResourcePrefix(StrEnum):
    """Resource name prefixes for 1C configuration objects (section 17.4.4)."""

    CATALOG = "Catalog"
    DOCUMENT = "Document"
    DOCUMENT_JOURNAL = "DocumentJournal"
    CONSTANT = "Constant"
    EXCHANGE_PLAN = "ExchangePlan"
    CHART_OF_ACCOUNTS = "ChartOfAccounts"
    CHART_OF_CALCULATION_TYPES = "ChartOfCalculationTypes"
    CHART_OF_CHARACTERISTIC_TYPES = "ChartOfCharacteristicTypes"
    INFORMATION_REGISTER = "InformationRegister"
    ACCUMULATION_REGISTER = "AccumulationRegister"
    CALCULATION_REGISTER = "CalculationRegister"
    ACCOUNTING_REGISTER = "AccountingRegister"
    BUSINESS_PROCESS = "BusinessProcess"
    TASK = "Task"


def resource_name(
    prefix: ResourcePrefix | str,
    object_name: str,
    suffix: str | None = None,
) -> str:
    """Build a resource name ``Prefix_ObjectName[_Suffix]``.

    *suffix* may be a tabular-section name, ``RowType``, ``RecordType``, etc.
    """
    prefix_value = prefix.value if isinstance(prefix, ResourcePrefix) else str(prefix)
    name = f"{prefix_value}_{object_name}"
    if suffix:
        name = f"{name}_{suffix}"
    return name


def format_key(key: Any) -> str:
    """Render the ``(...)`` key segment of a canonical instance URL.

    Accepts:

    * a single scalar (``guid'...'`` shorthand) -- ``format_key(some_guid)``
    * a mapping of key-part name -> value for composite keys --
      ``format_key({"Period": dt, "Валюта_Key": guid})``
    """
    if isinstance(key, Mapping):
        parts = [f"{name}={format_literal(value)}" for name, value in key.items()]
        return "(" + ",".join(parts) + ")"
    return "(" + format_literal(key) + ")"
