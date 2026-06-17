
from onec_odata import F, Query, and_, cast, isof, like, or_, startswith, substringof
from onec_odata.filter import endswith, raw
from onec_odata.types import Guid


def test_basic_comparisons():
    assert (F("Description") == "Главный").render() == "Description eq 'Главный'"
    assert (F("Цена") > 10).render() == "Цена gt 10"
    assert (F("Цена") >= 10).render() == "Цена ge 10"
    assert (F("Цена") < 10).render() == "Цена lt 10"
    assert (F("Цена") != "Пермь").render() == "Цена ne 'Пермь'"


def test_boolean_composition():
    expr = (F("Цена") > 10) & (F("Цена") < 100)
    assert expr.render() == "(Цена gt 10 and Цена lt 100)"
    expr2 = (F("Цена") < 10) | (F("Цена") > 100)
    assert expr2.render() == "(Цена lt 10 or Цена gt 100)"
    assert (~(F("Цена") == 10)).render() == "not (Цена eq 10)"


def test_combinators():
    expr = and_(F("a") == 1, F("b") == 2, F("c") == 3)
    assert expr.render() == "((a eq 1 and b eq 2) and c eq 3)"
    assert or_(F("a") == 1, F("b") == 2).render() == "(a eq 1 or b eq 2)"


def test_string_functions():
    assert startswith("Производитель", "ООО").render() == "startswith(Производитель, 'ООО') eq true"
    assert endswith("Производитель", "ООО").render() == "endswith(Производитель, 'ООО') eq true"
    assert substringof("Красный Октябрь", "Производитель").render() == (
        "substringof('Красный Октябрь', Производитель) eq true"
    )
    assert like("Наименование", "[^к]%").render() == "like(Наименование, '[^к]%') eq true"


def test_arithmetic_in_filter():
    assert ((F("Цена") + 5) > 10).render() == "(Цена add 5) gt 10"


def test_navigation():
    assert (F("Контрагент").nav("ИНН") == "77").render() == "Контрагент/ИНН eq '77'"
    assert (F("Контрагент/ИНН") == "77").render() == "Контрагент/ИНН eq '77'"


def test_cast_and_isof():
    g = Guid("0d4a79cb-9843-4147-bcd9-80ac3ca2b9c7")
    expr = F("ДокументПрихода") == cast(g, "Document_ПриходнаяНакладная")
    assert expr.render() == (
        "ДокументПрихода eq cast(guid'0d4a79cb-9843-4147-bcd9-80ac3ca2b9c7', "
        "'Document_ПриходнаяНакладная')"
    )
    assert isof("ДокументыПрихода", "Document_ПриходнаяНакладная").render() == (
        "isof(ДокументыПрихода, 'Document_ПриходнаяНакладная')"
    )


def test_nested_cast():
    # Documented example 17.4.5.2: cast through a composite reference chain.
    inner = cast("ОснованиеОтгрузки", "Document_Накладная")
    nested = cast(raw(inner.render() + "/МестоОтгрузки"), "Catalog_Склад")
    expr = F(nested.render() + "/Название") == "Основной в Москве"
    assert expr.render() == (
        "cast(cast(ОснованиеОтгрузки, 'Document_Накладная')/МестоОтгрузки, "
        "'Catalog_Склад')/Название eq 'Основной в Москве'"
    )


def test_lambda_any_all():
    q = F("Товары").any(lambda d: d.nav("Цена") > 10000)
    assert q.render() == "Товары/any(d: d/Цена gt 10000)"
    q2 = F("Товары").all(lambda d: d.nav("Цена") < 10000)
    assert q2.render() == "Товары/all(d: d/Цена lt 10000)"
    assert F("Товары").any().render() == "Товары/any()"


def test_in_helper():
    expr = F("Code").in_(["A", "B", "C"])
    assert expr.render() == "((Code eq 'A' or Code eq 'B') or Code eq 'C')"


def test_query_to_params():
    q = (
        Query()
        .filter(F("Цена") > 1000)
        .select("Ref_Key", "Code", "Description")
        .expand("Поставщик")
        .order_by("Description")
        .order_by_desc("Code")
        .top(50)
        .skip(10)
        .with_count()
        .allowed_only()
    )
    params = q.to_params()
    assert params["$filter"] == "Цена gt 1000"
    assert params["$select"] == "Ref_Key,Code,Description"
    assert params["$expand"] == "Поставщик"
    assert params["$orderby"] == "Description asc,Code desc"
    assert params["$top"] == "50"
    assert params["$skip"] == "10"
    assert params["$inlinecount"] == "allpages"
    assert params["allowedOnly"] == "true"


def test_query_and_filter_combines():
    q = Query().filter(F("a") == 1).and_filter(F("b") == 2)
    assert q.to_params()["$filter"] == "(a eq 1 and b eq 2)"


def test_query_copy_is_independent():
    base = Query().filter(F("a") == 1)
    clone = base.copy().top(5)
    assert "$top" not in base.to_params()
    assert clone.to_params()["$top"] == "5"
