from onec_odata.metadata import parse_metadata


def test_parse_entities_and_sets(sample_metadata_xml):
    meta = parse_metadata(sample_metadata_xml)
    assert meta.namespace == "StandardODATA"
    assert set(meta.entity_set_names) == {
        "Catalog_Товары",
        "InformationRegister_КурсыВалют",
    }

    goods = meta.entity_type_for_set("Catalog_Товары")
    assert goods is not None
    assert goods.key == ["Ref_Key"]
    assert "Цена" in goods.property_names
    assert goods.get_property("Цена").type == "Edm.Double"
    assert goods.get_property("Description").max_length == 150


def test_composite_key_entity(sample_metadata_xml):
    meta = parse_metadata(sample_metadata_xml)
    rec = meta.entity_type_for_set("InformationRegister_КурсыВалют")
    assert rec.key == ["Period", "Валюта_Key"]


def test_property_suffix_flags(sample_metadata_xml):
    meta = parse_metadata(sample_metadata_xml)
    goods = meta.entity_type_for_set("Catalog_Товары")

    key_prop = goods.get_property("Поставщик_Key")
    assert key_prop.is_key_ref
    assert key_prop.base_name == "Поставщик"

    disp = goods.get_property("РеквизитСоставной_Type")
    assert disp.is_dispatch
    assert disp.base_name == "РеквизитСоставной"

    vs = goods.get_property("Файл_Base64Data")
    assert vs.is_value_storage
    assert vs.base_name == "Файл"


def test_navigation_properties(sample_metadata_xml):
    meta = parse_metadata(sample_metadata_xml)
    goods = meta.entity_type_for_set("Catalog_Товары")
    navs = {n.name for n in goods.navigation_properties}
    assert navs == {"Поставщик"}


def test_navigation_target_resolves_via_association(sample_metadata_xml):
    meta = parse_metadata(sample_metadata_xml)
    goods = meta.entity_type_for_set("Catalog_Товары")
    nav = goods.navigation_properties[0]
    assert nav.name == "Поставщик"
    assert meta.navigation_target(nav) == "Catalog_Поставщики"


def test_function_import(sample_metadata_xml):
    meta = parse_metadata(sample_metadata_xml)
    fi = meta.function_import("SliceLast")
    assert fi is not None
    assert fi.http_method == "GET"
    assert {p.name for p in fi.parameters} == {"Period", "Condition"}
