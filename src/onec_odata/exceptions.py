"""Exception hierarchy for the 1C OData client.

The 1C standard OData interface reports two layers of error information:

* the HTTP status code (4xx -- client error, 5xx -- server error), and
* an optional *internal* error code with a human readable message, returned
  in the response body (see section 17.4.10 of the 1C documentation).

This module maps both layers onto a small, explicit exception hierarchy so
callers can react to specific failure modes (missing entity, access denied,
optimistic-lock conflict, ...) without parsing strings.
"""

from __future__ import annotations

from enum import IntEnum

__all__ = [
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


class ODataInternalCode(IntEnum):
    """1C-specific internal error codes (documentation section 17.4.10)."""

    NOT_SUPPORTED = 0
    PARSE_FAILED = 1
    INVALID_REQUEST_FORMAT = 2
    REPRESENTATION_NOT_SUPPORTED = 3
    INVALID_PROPERTY_VALUE = 4
    MISSING_REQUIRED_PROPERTY = 5
    INVALID_URL = 6
    MISSING_KEY_ELEMENT = 7
    ENTITY_TYPE_NOT_FOUND = 8
    ENTITY_INSTANCE_NOT_FOUND = 9
    PROPERTY_NOT_FOUND = 10
    METHOD_NOT_FOUND = 11
    MISSING_METHOD_ARGUMENT = 12
    TABULAR_ROW_CREATE_UNSUPPORTED = 13
    QUERY_OPTION_PARSE_ERROR = 14
    ENTITY_KEY_ALREADY_EXISTS = 15
    PROPERTY_ASSIGN_FAILED = 16
    LOAD_MODE_UNSUPPORTED = 17
    DUPLICATE_PROPERTY_NAMES = 18
    HTTP_METHOD_FORBIDDEN = 19
    ACCESS_RIGHTS_ERROR = 20
    FUNCTION_CALL_ERROR = 21

    @property
    def description(self) -> str:
        return _CODE_DESCRIPTIONS.get(self, "Неизвестный код ошибки")


_CODE_DESCRIPTIONS: dict[ODataInternalCode, str] = {
    ODataInternalCode.NOT_SUPPORTED: "Возможность не поддерживается",
    ODataInternalCode.PARSE_FAILED: "Не удалось разобрать строку",
    ODataInternalCode.INVALID_REQUEST_FORMAT: "Неверный формат запроса",
    ODataInternalCode.REPRESENTATION_NOT_SUPPORTED: "Запрошенный тип представления не поддерживается",
    ODataInternalCode.INVALID_PROPERTY_VALUE: "Неверное значение свойства",
    ODataInternalCode.MISSING_REQUIRED_PROPERTY: "Отсутствует обязательное значение свойства",
    ODataInternalCode.INVALID_URL: "Неверный URL",
    ODataInternalCode.MISSING_KEY_ELEMENT: "Не хватает элемента ключа сущности",
    ODataInternalCode.ENTITY_TYPE_NOT_FOUND: "Тип сущности не найден",
    ODataInternalCode.ENTITY_INSTANCE_NOT_FOUND: "Экземпляр сущности не найден",
    ODataInternalCode.PROPERTY_NOT_FOUND: "Запрошенное свойство не найдено",
    ODataInternalCode.METHOD_NOT_FOUND: "Метод не найден",
    ODataInternalCode.MISSING_METHOD_ARGUMENT: "Отсутствует обязательный аргумент метода",
    ODataInternalCode.TABULAR_ROW_CREATE_UNSUPPORTED: "Создание строк табличных частей напрямую не поддерживается",
    ODataInternalCode.QUERY_OPTION_PARSE_ERROR: "Ошибка разбора опций запроса",
    ODataInternalCode.ENTITY_KEY_ALREADY_EXISTS: "Сущность с таким ключом уже существует",
    ODataInternalCode.PROPERTY_ASSIGN_FAILED: "Не удалось присвоить свойство",
    ODataInternalCode.LOAD_MODE_UNSUPPORTED: "Объект не поддерживает режим загрузки данных",
    ODataInternalCode.DUPLICATE_PROPERTY_NAMES: "В объекте есть свойства с одинаковыми именами",
    ODataInternalCode.HTTP_METHOD_FORBIDDEN: "Использованный HTTP-метод запрещен в данном контексте",
    ODataInternalCode.ACCESS_RIGHTS_ERROR: "Ошибка прав доступа",
    ODataInternalCode.FUNCTION_CALL_ERROR: "Ошибка вызова функции",
}


class ODataError(Exception):
    """Base class for every error raised by this library."""


class ODataConnectionError(ODataError):
    """Network-level failure (DNS, TCP, TLS, timeout) -- no HTTP response."""


class ODataHTTPError(ODataError):
    """An HTTP error response (4xx/5xx) was returned by the server.

    Attributes
    ----------
    status_code:
        The HTTP status code of the response.
    message:
        Human readable message extracted from the response body, if any.
    internal_code:
        The 1C internal error code, when the server provided one.
    response:
        The raw ``httpx.Response`` for further inspection.
    """

    def __init__(
        self,
        status_code: int,
        message: str | None = None,
        *,
        internal_code: ODataInternalCode | int | None = None,
        response: object | None = None,
    ) -> None:
        self.status_code = status_code
        self.message = message
        self.internal_code: ODataInternalCode | int | None
        if internal_code is not None and not isinstance(internal_code, ODataInternalCode):
            try:
                self.internal_code = ODataInternalCode(int(internal_code))
            except ValueError:
                self.internal_code = int(internal_code)
        else:
            self.internal_code = internal_code
        self.response = response
        super().__init__(self._format())

    def _format(self) -> str:
        parts = [f"HTTP {self.status_code}"]
        if self.internal_code is not None:
            code = self.internal_code
            if isinstance(code, ODataInternalCode):
                parts.append(f"1C code {int(code)} ({code.description})")
            else:
                parts.append(f"1C code {code}")
        if self.message:
            parts.append(self.message)
        return ": ".join(parts)


class ODataClientError(ODataHTTPError):
    """A 4xx response -- the request was rejected by the server."""


class ODataServerError(ODataHTTPError):
    """A 5xx response -- the 1C server failed to process the request."""


class EntityNotFoundError(ODataClientError):
    """The requested entity instance was not found (internal code 9, HTTP 404)."""


class PropertyNotFoundError(ODataClientError):
    """A requested property does not exist (internal code 10)."""


class AccessDeniedError(ODataClientError):
    """Access rights error (internal code 20, typically HTTP 401/403).

    Raised, among others, when a result set contains records hidden by 1C
    row-level security and the ``allowedOnly`` option was not supplied.
    """


class MethodNotAllowedError(ODataClientError):
    """The HTTP method is forbidden in this context (internal code 19, HTTP 405)."""


class ConcurrencyError(ODataClientError):
    """Optimistic-lock conflict -- the ``DataVersion`` changed (HTTP 412)."""


class EntityAlreadyExistsError(ODataClientError):
    """An entity with the same key already exists (internal code 15)."""


def raise_for_response(
    status_code: int,
    *,
    message: str | None,
    internal_code: int | None,
    response: object | None,
) -> None:
    """Translate an HTTP error response into the most specific exception."""

    code: ODataInternalCode | int | None = None
    if internal_code is not None:
        try:
            code = ODataInternalCode(internal_code)
        except ValueError:
            code = internal_code

    def make(cls: type[ODataHTTPError]) -> ODataHTTPError:
        return cls(status_code, message=message, internal_code=internal_code, response=response)

    if status_code == 412:
        raise make(ConcurrencyError)
    if code == ODataInternalCode.ENTITY_INSTANCE_NOT_FOUND or status_code == 404:
        raise make(EntityNotFoundError)
    if code == ODataInternalCode.PROPERTY_NOT_FOUND:
        raise make(PropertyNotFoundError)
    if code == ODataInternalCode.ENTITY_KEY_ALREADY_EXISTS:
        raise make(EntityAlreadyExistsError)
    if code == ODataInternalCode.HTTP_METHOD_FORBIDDEN or status_code == 405:
        raise make(MethodNotAllowedError)
    if code == ODataInternalCode.ACCESS_RIGHTS_ERROR or status_code in (401, 403):
        raise make(AccessDeniedError)
    if 400 <= status_code < 500:
        raise make(ODataClientError)
    raise make(ODataServerError)
