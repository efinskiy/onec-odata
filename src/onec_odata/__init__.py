"""onec-odata -- a modern Python client for the 1C:Enterprise OData interface.

Quick start
-----------
>>> from onec_odata import ODataClient, Query, F
>>> with ODataClient("http://host/base", auth=("user", "pass")) as client:
...     goods = client.catalog("Товары")
...     page = goods.list(
...         Query().filter(F("Цена") > 1000).select("Ref_Key", "Description").top(20)
...     )
...     for item in page:
...         print(item.ref_key, item["Description"])
"""

from __future__ import annotations

from .client import EntitySet, JsonMetadataLevel, ODataClient, RequestDebug
from .entity import Entity, EntityList
from .exceptions import (
    AccessDeniedError,
    ConcurrencyError,
    EntityAlreadyExistsError,
    EntityNotFoundError,
    MethodNotAllowedError,
    ODataClientError,
    ODataConnectionError,
    ODataError,
    ODataHTTPError,
    ODataInternalCode,
    ODataServerError,
    PropertyNotFoundError,
)
from .filter import (
    F,
    Field,
    and_,
    cast,
    concat,
    endswith,
    isof,
    like,
    not_,
    or_,
    raw,
    startswith,
    substring,
    substringof,
)
from .metadata import EntityType, Metadata, Property, parse_metadata
from .query import Order, Query
from .types import Guid, format_datetime, format_guid, format_literal
from .url import ResourcePrefix, resource_name

__version__ = "0.1.0"

__all__ = [
    "__version__",
    # client
    "ODataClient",
    "EntitySet",
    "JsonMetadataLevel",
    "RequestDebug",
    # query / filter
    "Query",
    "Order",
    "F",
    "Field",
    "and_",
    "or_",
    "not_",
    "raw",
    "cast",
    "isof",
    "concat",
    "substring",
    "substringof",
    "startswith",
    "endswith",
    "like",
    # data model
    "Entity",
    "EntityList",
    "Guid",
    # metadata
    "Metadata",
    "EntityType",
    "Property",
    "parse_metadata",
    # types / url
    "format_literal",
    "format_guid",
    "format_datetime",
    "ResourcePrefix",
    "resource_name",
    # exceptions
    "ODataError",
    "ODataConnectionError",
    "ODataHTTPError",
    "ODataClientError",
    "ODataServerError",
    "EntityNotFoundError",
    "PropertyNotFoundError",
    "AccessDeniedError",
    "MethodNotAllowedError",
    "ConcurrencyError",
    "EntityAlreadyExistsError",
    "ODataInternalCode",
]
