"""Synchronous 1C:Enterprise OData client built on :mod:`httpx`.

Design goals
------------
* **Correct OData v3 semantics** -- typed literals, ``$metadata`` parsing,
  the 1C suffix conventions and 1C-only operations (Post/Unpost, virtual
  tables, ``allowedOnly``, optimistic locking, data-load mode).
* **Ergonomics** -- a fluent :class:`~onec_odata.query.Query`, an
  :class:`EntitySet` handle per resource, transparent error translation.
* **JSON-first** -- all data operations use JSON; ``$metadata`` is fetched as
  XML (the only form 1C serves) and parsed into a rich model.
"""

from __future__ import annotations

import json as _json
import logging
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from types import TracebackType
from typing import Any
from urllib.parse import quote, unquote_plus
from xml.etree import ElementTree as ET

import httpx

from .entity import Entity, EntityList
from .exceptions import ODataConnectionError, raise_for_response
from .metadata import Metadata, parse_metadata
from .query import Query
from .types import to_json_value
from .url import STANDARD_ODATA_PATH, format_key

__all__ = ["ODataClient", "EntitySet", "JsonMetadataLevel", "RequestDebug"]

#: Library logger. Requests are logged here at ``DEBUG`` level regardless of the
#: client ``debug`` flag, so power users can route them via ``logging`` config:
#: ``logging.getLogger("onec_odata").setLevel(logging.DEBUG)``.
logger = logging.getLogger("onec_odata")

# Headers that must never appear verbatim in debug output.
_SENSITIVE_HEADERS = frozenset({"authorization", "cookie", "set-cookie"})


class JsonMetadataLevel:
    """Accept-header metadata levels for JSON responses (documentation 17.4.7)."""

    NONE = "application/json;odata=nometadata"
    MINIMAL = "application/json;odata=minimalmetadata"
    FULL = "application/json;odata=fullmetadata"


# Header that makes 1C write as if ОбменДанными.Загрузка = Истина (17.4.13.1.6).
DATA_LOAD_MODE_HEADER = "1C_OData-DataLoadMode"


@dataclass(slots=True)
class RequestDebug:
    """Inspectable record of a single request, passed to a debug callback.

    ``url`` is percent-decoded for readability (so Cyrillic and the ``$filter``
    operators are shown as written), while ``raw_url`` is exactly what went on
    the wire.
    """

    method: str
    url: str
    raw_url: str
    headers: dict[str, str]
    body: Any
    status_code: int | None
    elapsed_ms: float | None

    def format(self) -> str:
        """A compact one-to-few line rendering for printing/logging."""
        status = "" if self.status_code is None else f" -> {self.status_code}"
        timing = "" if self.elapsed_ms is None else f" ({self.elapsed_ms:.0f} ms)"
        lines = [f"[onec-odata] {self.method} {self.url}{status}{timing}"]
        if self.body is not None:
            body = self.body
            if not isinstance(body, str):
                try:
                    body = _json.dumps(body, ensure_ascii=False)
                except (TypeError, ValueError):
                    body = repr(body)
            lines.append(f"             body: {body}")
        return "\n".join(lines)


def _normalise_payload(data: Any) -> Any:
    """Recursively convert Python values (Guid/datetime/...) for a JSON body."""
    if isinstance(data, Mapping):
        return {key: _normalise_payload(value) for key, value in data.items()}
    if isinstance(data, (list, tuple)):
        return [_normalise_payload(item) for item in data]
    return to_json_value(data)


# Characters left literal inside a query *value*. The crucial rule for 1C: a
# space MUST be percent-encoded as ``%20`` -- 1C does **not** treat ``+`` as a
# space inside ``$filter`` (it reads ``+`` as the addition operator), producing
# misleading "Операция не разрешена в предложении ГДЕ" / AUTOORDER 500 errors.
# httpx's default query encoder uses ``+`` for spaces, so we build the query
# string ourselves with :func:`urllib.parse.quote`, which uses ``%20``.
_QUERY_VALUE_SAFE = "$,:/()'"


def _build_query(params: Mapping[str, Any]) -> str:
    """Encode query parameters the way 1C expects (spaces as ``%20``)."""
    return "&".join(
        f"{quote(str(key), safe='$')}={quote(str(value), safe=_QUERY_VALUE_SAFE)}"
        for key, value in params.items()
    )


def _with_query(path: str, params: Mapping[str, Any] | None) -> str:
    """Append an encoded query string to *path* (no-op when there are none)."""
    if not params:
        return path
    return f"{path}?{_build_query(params)}"


class ODataClient:
    """A client bound to one published 1C information base.

    Parameters
    ----------
    base_url:
        The information-base URL, e.g. ``http://host/base``. The
        ``odata/standard.odata`` segment is appended automatically.
    auth:
        ``(username, password)`` for HTTP Basic auth, or any ``httpx.Auth``.
    token:
        A bearer token (sets ``Authorization: Bearer ...``) as an alternative
        to ``auth``.
    timeout:
        Request timeout in seconds.
    verify:
        TLS certificate verification (pass ``False`` for self-signed dev bases).
    headers:
        Extra default headers merged into every request.
    json_metadata_level:
        One of :class:`JsonMetadataLevel` values controlling how much metadata
        1C embeds in JSON responses.
    http_client:
        An existing ``httpx.Client`` to reuse (advanced; overrides the auth/
        timeout/verify options).
    """

    def __init__(
        self,
        base_url: str,
        *,
        auth: tuple[str, str] | httpx.Auth | None = None,
        token: str | None = None,
        timeout: float = 30.0,
        verify: bool = True,
        headers: Mapping[str, str] | None = None,
        json_metadata_level: str = JsonMetadataLevel.MINIMAL,
        odata_path: str = STANDARD_ODATA_PATH,
        http_client: httpx.Client | None = None,
        debug: bool | Callable[[RequestDebug], None] = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.service_root = f"{self.base_url}/{odata_path.strip('/')}/"
        self.json_metadata_level = json_metadata_level

        #: When truthy, every request is reported. ``True`` prints the decoded
        #: URL (and body) to ``stderr``; a callable receives a
        #: :class:`RequestDebug` instead. Settable at runtime.
        self.debug = debug
        #: The most recent ``httpx.Request`` / ``httpx.Response`` (for
        #: programmatic inspection, even when ``debug`` is off).
        self.last_request: httpx.Request | None = None
        self.last_response: httpx.Response | None = None

        default_headers = {
            "Accept": json_metadata_level,
            "Accept-Charset": "UTF-8",
        }
        if token:
            default_headers["Authorization"] = f"Bearer {token}"
        if headers:
            default_headers.update(headers)

        self._owns_client = http_client is None
        if http_client is not None:
            self._http = http_client
        else:
            client_auth = httpx.BasicAuth(*auth) if isinstance(auth, tuple) else auth
            self._http = httpx.Client(
                base_url=self.service_root,
                auth=client_auth,
                timeout=timeout,
                verify=verify,
                headers=default_headers,
            )
        self._metadata: Metadata | None = None

    # -- lifecycle ---------------------------------------------------------

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> ODataClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # -- low-level request -------------------------------------------------

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
        data_load_mode: bool = False,
    ) -> httpx.Response:
        """Issue a request relative to the service root and check for errors.

        Returns the raw ``httpx.Response``. 4xx/5xx responses are translated
        into the appropriate :mod:`~onec_odata.exceptions` subclass.
        """
        request_headers = dict(headers) if headers else {}
        if data_load_mode:
            request_headers[DATA_LOAD_MODE_HEADER] = "true"

        body = _normalise_payload(json) if json is not None else None

        # Build the request up front so the final, fully-resolved URL (base +
        # path + encoded params) is available for debugging. We encode the
        # query ourselves (spaces as %20) rather than via httpx's params= to
        # avoid '+' which 1C mis-parses inside $filter -- see _build_query.
        request = self._http.build_request(
            method,
            _with_query(path, params),
            json=body,
            headers=request_headers or None,
        )
        self.last_request = request

        start = time.perf_counter()
        try:
            response = self._http.send(request)
        except httpx.HTTPError as exc:  # network/transport failure
            self._emit_debug(request, body, None, None)
            raise ODataConnectionError(str(exc)) from exc

        self.last_response = response
        elapsed_ms = (time.perf_counter() - start) * 1000
        self._emit_debug(request, body, response.status_code, elapsed_ms)

        if response.is_error:
            self._raise(response)
        return response

    def _emit_debug(
        self,
        request: httpx.Request,
        body: Any,
        status_code: int | None,
        elapsed_ms: float | None,
    ) -> None:
        """Report a request to the logger and, if enabled, the debug sink."""
        want_log = logger.isEnabledFor(logging.DEBUG)
        if not self.debug and not want_log:
            return

        raw_url = str(request.url)
        info = RequestDebug(
            method=request.method,
            url=unquote_plus(raw_url),
            raw_url=raw_url,
            headers={
                k: ("***" if k.lower() in _SENSITIVE_HEADERS else v)
                for k, v in request.headers.items()
            },
            body=body,
            status_code=status_code,
            elapsed_ms=elapsed_ms,
        )

        if want_log:
            logger.debug("%s %s -> %s", info.method, info.url, info.status_code)
        if not self.debug:
            return
        if callable(self.debug):
            self.debug(info)
        else:
            print(info.format(), file=sys.stderr)

    def build_url(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
    ) -> str:
        """Return the fully-resolved, human-readable URL **without sending**.

        Handy for inspecting what a query will produce::

            client.build_url("Catalog_Товары", Query().filter(F("Цена") > 10).to_params())
        """
        request = self._http.build_request("GET", _with_query(path, params))
        return unquote_plus(str(request.url))

    def _raise(self, response: httpx.Response) -> None:
        message, internal_code = self._extract_error(response)
        raise_for_response(
            response.status_code,
            message=message,
            internal_code=internal_code,
            response=response,
        )

    @staticmethod
    def _extract_error(response: httpx.Response) -> tuple[str | None, int | None]:
        """Pull the 1C message and internal code out of an error body.

        1C returns errors as either a JSON ``{"odata.error": {...}}`` object or
        the XML ``<m:error><m:code/><m:message/></m:error>`` form (17.4.10).
        """
        content_type = response.headers.get("content-type", "")
        text = response.text
        if "json" in content_type:
            try:
                payload = response.json()
            except _json.JSONDecodeError:
                return text or None, None
            err = payload.get("odata.error") or payload.get("error") or {}
            code = err.get("code")
            message = err.get("message")
            if isinstance(message, Mapping):
                message = message.get("value")
            return message or None, _safe_int(code)
        # Try XML.
        if text and text.lstrip().startswith("<"):
            try:
                root = ET.fromstring(text)
            except ET.ParseError:
                return text, None
            code_el = _find_local(root, "code")
            msg_el = _find_local(root, "message")
            code = code_el.text if code_el is not None else None
            message = msg_el.text if msg_el is not None else None
            return message, _safe_int(code)
        return text or None, None

    # -- metadata ----------------------------------------------------------

    def metadata(self, *, refresh: bool = False) -> Metadata:
        """Fetch and parse ``$metadata`` (cached after the first call)."""
        if self._metadata is None or refresh:
            response = self.request(
                "GET", "$metadata", headers={"Accept": "application/xml"}
            )
            self._metadata = parse_metadata(response.content)
        return self._metadata

    def service_document(self) -> list[str]:
        """Return the list of available entity-set names (GET service root)."""
        response = self.request("GET", "", headers={"Accept": JsonMetadataLevel.MINIMAL})
        payload = response.json()
        entries = payload.get("value", [])
        return [e.get("name", e.get("url", "")) for e in entries]

    # -- entity-set access -------------------------------------------------

    def entity_set(self, name: str) -> EntitySet:
        """Return a handle for working with the named entity set/resource."""
        return EntitySet(self, name)

    # Convenience factories for the common 1C object kinds.
    def catalog(self, name: str) -> EntitySet:
        return self.entity_set(f"Catalog_{name}")

    def document(self, name: str) -> EntitySet:
        return self.entity_set(f"Document_{name}")

    def information_register(self, name: str) -> EntitySet:
        return self.entity_set(f"InformationRegister_{name}")

    def accumulation_register(self, name: str) -> EntitySet:
        return self.entity_set(f"AccumulationRegister_{name}")

    def accounting_register(self, name: str) -> EntitySet:
        return self.entity_set(f"AccountingRegister_{name}")

    def constant(self, name: str) -> EntitySet:
        return self.entity_set(f"Constant_{name}")


class EntitySet:
    """A handle bound to one resource (entity set) of a 1C OData service."""

    def __init__(self, client: ODataClient, name: str) -> None:
        self.client = client
        self.name = name

    # -- read --------------------------------------------------------------

    def list(self, query: Query | Mapping[str, Any] | None = None) -> EntityList:
        """GET the collection, returning a page of entities."""
        params = Query.ensure(query).to_params()
        response = self.client.request("GET", self.name, params=params)
        return EntityList.from_payload(response.json())

    def url(
        self,
        query: Query | Mapping[str, Any] | None = None,
        key: Any = None,
    ) -> str:
        """Preview the request URL for this resource **without sending it**.

        >>> goods.url(Query().filter(F("Цена") > 1000).select("Ref_Key").top(5))
        'http://host/base/odata/standard.odata/Catalog_Товары?$filter=Цена gt 1000&...'
        """
        path = self.name if key is None else f"{self.name}{format_key(key)}"
        return self.client.build_url(path, Query.ensure(query).to_params())

    def get(
        self,
        key: Any,
        query: Query | Mapping[str, Any] | None = None,
    ) -> Entity:
        """GET a single entity by key (scalar or mapping of composite parts)."""
        params = Query.ensure(query).to_params()
        path = f"{self.name}{format_key(key)}"
        response = self.client.request("GET", path, params=params)
        return Entity(response.json())

    def count(self, query: Query | Mapping[str, Any] | None = None) -> int:
        """GET ``/$count`` -- the size of the (optionally filtered) collection."""
        params = Query.ensure(query).to_params()
        response = self.client.request(
            "GET", f"{self.name}/$count", params=params, headers={"Accept": "text/plain"}
        )
        return int(response.text.strip())

    def iterate(
        self,
        query: Query | Mapping[str, Any] | None = None,
        *,
        page_size: int = 1000,
    ) -> Iterator[Entity]:
        """Yield every matching entity, paging transparently via $top/$skip."""
        base = Query.ensure(query).copy()
        skip = 0
        while True:
            page = base.copy().top(page_size).skip(skip)
            items = self.list(page)
            if not items:
                return
            yield from items
            if len(items) < page_size:
                return
            skip += page_size

    # -- write -------------------------------------------------------------

    def create(self, data: Mapping[str, Any], *, data_load_mode: bool = False) -> Entity:
        """POST a new entity; returns the created entity as 1C echoes it."""
        response = self.client.request(
            "POST", self.name, json=dict(data), data_load_mode=data_load_mode
        )
        return Entity(response.json())

    def update(
        self,
        key: Any,
        data: Mapping[str, Any],
        *,
        if_match: str | None = None,
        data_load_mode: bool = False,
    ) -> Entity:
        """PATCH an entity -- only the supplied properties are changed."""
        return self._write("PATCH", key, data, if_match, data_load_mode)

    def replace(
        self,
        key: Any,
        data: Mapping[str, Any],
        *,
        if_match: str | None = None,
        data_load_mode: bool = False,
    ) -> Entity:
        """PUT an entity -- all properties must be supplied (17.4.13.1.3)."""
        return self._write("PUT", key, data, if_match, data_load_mode)

    def _write(
        self,
        method: str,
        key: Any,
        data: Mapping[str, Any],
        if_match: str | None,
        data_load_mode: bool,
    ) -> Entity:
        headers = {"If-Match": if_match} if if_match else None
        path = f"{self.name}{format_key(key)}"
        response = self.client.request(
            method, path, json=dict(data), headers=headers, data_load_mode=data_load_mode
        )
        if response.status_code == 204 or not response.content:
            return Entity()
        return Entity(response.json())

    def delete(self, key: Any, *, if_match: str | None = None) -> None:
        """DELETE an entity. Note: 1C deletes immediately (no deletion mark)."""
        headers = {"If-Match": if_match} if if_match else None
        path = f"{self.name}{format_key(key)}"
        self.client.request("DELETE", path, headers=headers)

    # -- documents ---------------------------------------------------------

    def post_document(self, key: Any, *, operational: bool = True) -> None:
        """Post (провести) a document via the ``/Post`` action (17.4.13.1.7)."""
        path = f"{self.name}{format_key(key)}/Post"
        params = {"PostingModeOperational": "true" if operational else "false"}
        self.client.request("POST", path, params=params)

    def unpost_document(self, key: Any) -> None:
        """Cancel posting (отмена проведения) via the ``/Unpost`` action."""
        path = f"{self.name}{format_key(key)}/Unpost"
        self.client.request("POST", path)

    # -- functions / virtual tables ---------------------------------------

    def call(
        self,
        function: str,
        parameters: Mapping[str, Any] | None = None,
        query: Query | Mapping[str, Any] | None = None,
    ) -> EntityList:
        """Invoke a bound function / virtual table (e.g. ``SliceLast``).

        The parameters are rendered as OData v3 literals inside the function's
        ``(...)`` call, e.g.::

            register.call("SliceLast", {"Period": some_datetime})
            register.call("Balance", {"Condition": "Товар_Key eq guid'...'"})
        """
        call_segment = _render_function_call(function, parameters)
        path = f"{self.name}/{call_segment}"
        params = Query.ensure(query).to_params()
        response = self.client.request("GET", path, params=params)
        payload = response.json()
        if "value" in payload:
            return EntityList.from_payload(payload)
        # Single-object function result.
        return EntityList([Entity(payload)])


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------


#: Function parameters whose string value is a filter expression and must be
#: wrapped in single quotes verbatim (1C nests quotes, it does not escape them):
#: ``Condition='Валюта_Key eq guid'value''`` (documentation 17.4.9).
_CONDITION_PARAMS = frozenset({"Condition", "AccountCondition", "ExtraDimensions"})


def _render_function_call(function: str, parameters: Mapping[str, Any] | None) -> str:
    from .types import format_literal

    if not parameters:
        return f"{function}()"
    parts = []
    for name, value in parameters.items():
        if name in _CONDITION_PARAMS and isinstance(value, str):
            rendered = f"'{value}'"
        else:
            rendered = format_literal(value)
        parts.append(f"{name}={rendered}")
    return f"{function}(" + ",".join(parts) + ")"


def _safe_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        return None


def _find_local(root: ET.Element, name: str) -> ET.Element | None:
    if root.tag.rsplit("}", 1)[-1] == name:
        return root
    for child in root.iter():
        if child.tag.rsplit("}", 1)[-1] == name:
            return child
    return None
