import datetime as dt
import json

import httpx
import pytest

from onec_odata import (
    EntityNotFoundError,
    F,
    Guid,
    JsonMetadataLevel,
    ODataClient,
    Query,
)

SERVICE_ROOT = "http://host/base/odata/standard.odata/"


class Recorder:
    """Captures the last request and serves a scripted response."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.responder = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responder(request)

    @property
    def last(self) -> httpx.Request:
        return self.requests[-1]


def make_client(recorder: Recorder, responder) -> ODataClient:
    recorder.responder = responder
    http_client = httpx.Client(
        base_url=SERVICE_ROOT,
        transport=httpx.MockTransport(recorder.handler),
        headers={"Accept": JsonMetadataLevel.MINIMAL},
    )
    return ODataClient("http://host/base", http_client=http_client)


def json_response(payload, status=200) -> httpx.Response:
    return httpx.Response(
        status, content=json.dumps(payload).encode(), headers={"content-type": "application/json"}
    )


def test_list_collection_builds_url_and_params():
    rec = Recorder()
    client = make_client(
        rec, lambda r: json_response({"value": [{"Ref_Key": "g1", "Description": "A"}]})
    )
    goods = client.catalog("Товары")
    page = goods.list(Query().filter(F("Цена") > 1000).select("Ref_Key", "Description").top(5))

    assert len(page) == 1
    assert page[0]["Description"] == "A"
    req = rec.last
    assert req.method == "GET"
    assert req.url.path == "/base/odata/standard.odata/Catalog_Товары"
    assert req.url.params["$filter"] == "Цена gt 1000"
    assert req.url.params["$select"] == "Ref_Key,Description"
    assert req.url.params["$top"] == "5"


def test_inlinecount_total():
    rec = Recorder()
    payload = {"odata.count": "19", "value": [{"Ref_Key": "g1"}]}
    client = make_client(rec, lambda r: json_response(payload))
    page = client.catalog("Товары").list(Query().with_count())
    assert page.total_count == 19


def test_get_by_scalar_key():
    rec = Recorder()
    g = Guid("41aa6331-954f-11e3-814b-005056c00008")
    client = make_client(rec, lambda r: json_response({"Ref_Key": str(g), "DataVersion": "AAA"}))
    entity = client.catalog("Товары").get(g)
    assert entity.ref_key == g
    assert entity.data_version == "AAA"
    assert "(guid'41aa6331-954f-11e3-814b-005056c00008')" in str(rec.last.url)


def test_get_by_composite_key():
    from urllib.parse import unquote

    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"Курс": 1.0}))
    key = {
        "Period": dt.datetime(2008, 2, 5),
        "Валюта_Key": Guid("9d5c4222-8c4c-11db-a9b0-00055d49b45e"),
    }
    client.information_register("КурсыВалют").get(key)
    decoded = unquote(str(rec.last.url))
    assert "InformationRegister_КурсыВалют(" in decoded
    assert "Period=datetime'2008-02-05T00:00:00'" in decoded
    assert "Валюта_Key=guid'9d5c4222-8c4c-11db-a9b0-00055d49b45e'" in decoded


def test_count_endpoint():
    rec = Recorder()
    client = make_client(
        rec, lambda r: httpx.Response(200, content=b"42", headers={"content-type": "text/plain"})
    )
    n = client.catalog("Товары").count(Query().filter(F("Цена") > 500))
    assert n == 42
    assert rec.last.url.path.endswith("/Catalog_Товары/$count")


def test_create_normalises_guid_and_datetime():
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"Ref_Key": "new"}, status=201))
    client.catalog("Товары").create(
        {
            "Description": "Шлепанцы",
            "Поставщик_Key": Guid("086715b0-f348-11db-a9c5-00055d49b45e"),
            "Дата": dt.datetime(2015, 1, 1, 12, 0, 0),
        }
    )
    body = json.loads(rec.last.content)
    assert body["Поставщик_Key"] == "086715b0-f348-11db-a9c5-00055d49b45e"
    assert body["Дата"] == "2015-01-01T12:00:00"
    assert rec.last.method == "POST"


def test_update_patch_with_if_match():
    rec = Recorder()
    client = make_client(rec, lambda r: httpx.Response(204))
    g = Guid("41aa6331-954f-11e3-814b-005056c00008")
    client.catalog("Товары").update(g, {"Description": "X"}, if_match="VER1")
    assert rec.last.method == "PATCH"
    assert rec.last.headers["If-Match"] == "VER1"


def test_delete():
    rec = Recorder()
    client = make_client(rec, lambda r: httpx.Response(204))
    client.catalog("Товары").delete(Guid("41aa6331-954f-11e3-814b-005056c00008"))
    assert rec.last.method == "DELETE"


def test_post_document():
    rec = Recorder()
    client = make_client(rec, lambda r: httpx.Response(200))
    g = Guid("41aa6331-954f-11e3-814b-005056c00008")
    client.document("РасходТоваров").post_document(g, operational=False)
    assert rec.last.url.path.endswith("/Post")
    assert rec.last.url.params["PostingModeOperational"] == "false"


def test_unpost_document():
    rec = Recorder()
    client = make_client(rec, lambda r: httpx.Response(200))
    client.document("РасходТоваров").unpost_document(Guid("41aa6331-954f-11e3-814b-005056c00008"))
    assert rec.last.url.path.endswith("/Unpost")


def test_function_call_renders_condition():
    from urllib.parse import unquote

    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"value": [{"Курс": 1.0}]}))
    client.information_register("КурсыВалют").call(
        "SliceLast", {"Condition": "Валюта_Key eq guid'abc'"}
    )
    decoded = unquote(str(rec.last.url))
    assert "/SliceLast(Condition='Валюта_Key eq guid'abc'')" in decoded


def test_data_load_mode_header():
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"Ref_Key": "x"}, status=201))
    client.catalog("Товары").create({"Description": "X"}, data_load_mode=True)
    assert rec.last.headers["1C_OData-DataLoadMode"] == "true"


def test_error_translation_json():
    rec = Recorder()

    def responder(r):
        return httpx.Response(
            404,
            content=json.dumps(
                {"odata.error": {"code": "9", "message": {"value": "Экземпляр не найден"}}}
            ).encode(),
            headers={"content-type": "application/json"},
        )

    client = make_client(rec, responder)
    with pytest.raises(EntityNotFoundError) as exc:
        client.catalog("Товары").get(Guid("41aa6331-954f-11e3-814b-005056c00008"))
    assert exc.value.status_code == 404
    assert int(exc.value.internal_code) == 9
    assert "не найден" in exc.value.message


def test_error_translation_xml():
    rec = Recorder()

    def responder(r):
        body = (
            '<m:error xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">'
            "<m:code>9</m:code><m:message>не найден</m:message></m:error>"
        )
        return httpx.Response(404, content=body.encode(), headers={"content-type": "application/xml"})

    client = make_client(rec, responder)
    with pytest.raises(EntityNotFoundError) as exc:
        client.catalog("Товары").get(Guid("41aa6331-954f-11e3-814b-005056c00008"))
    assert int(exc.value.internal_code) == 9


def test_metadata_parsed_and_cached(sample_metadata_xml):
    rec = Recorder()
    calls = {"n": 0}

    def responder(r):
        calls["n"] += 1
        return httpx.Response(
            200, content=sample_metadata_xml.encode(), headers={"content-type": "application/xml"}
        )

    client = make_client(rec, responder)
    meta1 = client.metadata()
    meta2 = client.metadata()
    assert meta1 is meta2  # cached
    assert calls["n"] == 1
    assert "Catalog_Товары" in meta1.entity_set_names


def test_filter_spaces_encoded_as_percent20_not_plus():
    # Regression: 1C does not treat '+' as a space inside $filter, so spaces
    # must be percent-encoded as %20. httpx's default params= encoder uses '+'.
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"value": []}))
    client.catalog("Товары").list(Query().filter(F("Description") == "Главный"))
    raw = str(rec.last.url)
    query = raw.split("?", 1)[1]
    assert "%20" in query
    assert "+" not in query
    # httpx still decodes the params back correctly:
    assert rec.last.url.params["$filter"] == "Description eq 'Главный'"


def test_url_preview_uses_percent20():
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"value": []}))
    # build_url returns a decoded, readable URL (spaces shown as spaces)...
    assert "Цена gt 1000" in client.catalog("Товары").url(Query().filter(F("Цена") > 1000))
    # ...but nothing with '+' is what would be sent.
    assert not rec.requests


def test_debug_callback_receives_decoded_url():
    rec = Recorder()
    captured = []
    http_client = httpx.Client(
        base_url=SERVICE_ROOT,
        transport=httpx.MockTransport(rec.handler),
        headers={"Accept": JsonMetadataLevel.MINIMAL, "Authorization": "Basic SECRET"},
    )
    rec.responder = lambda r: json_response({"value": []})
    client = ODataClient("http://host/base", http_client=http_client, debug=captured.append)

    client.catalog("Товары").list(Query().filter(F("Цена") > 1000).select("Ref_Key").top(5))

    assert len(captured) == 1
    info = captured[0]
    assert info.method == "GET"
    # URL is decoded for readability (Cyrillic + filter operators visible).
    assert "Catalog_Товары" in info.url
    assert "$filter=Цена gt 1000" in info.url
    assert info.status_code == 200
    # Sensitive headers are redacted.
    assert info.headers.get("authorization") == "***"


def test_debug_true_prints_to_stderr(capsys):
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"value": []}))
    client.debug = True
    client.catalog("Товары").list(Query().filter(F("Code") == "A"))
    err = capsys.readouterr().err
    assert "[onec-odata] GET" in err
    assert "$filter=Code eq 'A'" in err


def test_debug_body_shown_for_writes():
    rec = Recorder()
    captured = []
    client = make_client(rec, lambda r: json_response({"Ref_Key": "x"}, status=201))
    client.debug = captured.append
    client.catalog("Товары").create({"Description": "Шлепанцы", "Поставщик_Key": Guid(
        "086715b0-f348-11db-a9c5-00055d49b45e")})
    assert captured[0].method == "POST"
    assert "Шлепанцы" in captured[0].format()


def test_last_request_captured_without_debug():
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"value": []}))
    client.catalog("Товары").list(Query().top(3))
    assert client.last_request is not None
    assert client.last_response is not None
    from urllib.parse import unquote_plus
    assert "$top=3" in unquote_plus(str(client.last_request.url))


def test_entityset_url_preview_without_sending():
    rec = Recorder()
    client = make_client(rec, lambda r: json_response({"value": []}))
    url = client.catalog("Товары").url(Query().filter(F("Цена") > 10).select("Ref_Key"))
    # Nothing was sent.
    assert not rec.requests
    assert url.endswith("Catalog_Товары?$filter=Цена gt 10&$select=Ref_Key")


def test_iterate_pages():
    rec = Recorder()
    pages = [
        {"value": [{"Ref_Key": f"g{i}"} for i in range(2)]},
        {"value": [{"Ref_Key": "g2"}]},
    ]

    def responder(r):
        skip = int(r.url.params.get("$skip", "0"))
        if skip == 0:
            return json_response(pages[0])
        return json_response(pages[1])

    client = make_client(rec, responder)
    items = list(client.catalog("Товары").iterate(page_size=2))
    assert [i["Ref_Key"] for i in items] == ["g0", "g1", "g2"]
