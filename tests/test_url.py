import datetime as dt

from onec_odata.types import Guid
from onec_odata.url import ResourcePrefix, format_key, resource_name


def test_resource_name():
    assert resource_name(ResourcePrefix.CATALOG, "Товары") == "Catalog_Товары"
    assert resource_name("Document", "РасходТовара", "Товары") == "Document_РасходТовара_Товары"


def test_scalar_key():
    g = Guid("41aa6331-954f-11e3-814b-005056c00008")
    assert format_key(g) == "(guid'41aa6331-954f-11e3-814b-005056c00008')"


def test_composite_key():
    key = {
        "Period": dt.datetime(2008, 2, 5),
        "Валюта_Key": Guid("9d5c4222-8c4c-11db-a9b0-00055d49b45e"),
    }
    assert format_key(key) == (
        "(Period=datetime'2008-02-05T00:00:00',"
        "Валюта_Key=guid'9d5c4222-8c4c-11db-a9b0-00055d49b45e')"
    )


def test_string_key_with_int():
    key = {"Ref_Key": Guid("41aa6331-954f-11e3-814b-005056c00008"), "LineNumber": 1}
    assert format_key(key) == (
        "(Ref_Key=guid'41aa6331-954f-11e3-814b-005056c00008',LineNumber=1)"
    )
