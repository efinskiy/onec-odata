"""Parser and object model for the 1C ``$metadata`` (CSDL v3) document.

1C only ever serves ``$metadata`` as an XML CSDL (Common Schema Definition
Language) document, regardless of the ``$format`` requested. The document uses
the OData v3 / EDMX 1.0 schema with the ``StandardODATA`` namespace.

Robustness notes -- the reasons naive parsers choke on 1C metadata:

* **Namespace drift.** Depending on the platform version, the EDMX and EDM
  namespace URIs differ slightly. We therefore match elements by their *local*
  name and ignore the namespace URI entirely.
* **Cyrillic identifiers.** Entity, property and navigation names are Russian.
  Everything here is plain ``str`` (Unicode), so this is transparent.
* **Dispatch / key / value-storage properties.** 1C emits companion
  properties such as ``Контрагент_Key``, ``Реквизит_Type`` and
  ``Файл_Base64Data``. We surface these via :class:`Property` flags so callers
  can reason about them without string-suffix guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

__all__ = [
    "Property",
    "NavigationProperty",
    "EntityType",
    "ComplexType",
    "EntitySet",
    "FunctionImport",
    "FunctionParameter",
    "Association",
    "AssociationEnd",
    "Schema",
    "Metadata",
    "parse_metadata",
]


def _localname(tag: str) -> str:
    """Strip the ``{namespace}`` prefix from an ElementTree tag."""
    return tag.rsplit("}", 1)[-1]


def _iter(elem: ET.Element, name: str):
    """Yield direct children of *elem* whose local name equals *name*."""
    for child in elem:
        if _localname(child.tag) == name:
            yield child


def _find(elem: ET.Element, name: str) -> ET.Element | None:
    for child in _iter(elem, name):
        return child
    return None


@dataclass(slots=True)
class Property:
    """A scalar property of an entity or complex type."""

    name: str
    type: str
    nullable: bool = True
    max_length: int | None = None

    @property
    def is_key_ref(self) -> bool:
        """``True`` for the ``*_Key`` companion of a reference attribute."""
        return self.name.endswith("_Key")

    @property
    def is_dispatch(self) -> bool:
        """``True`` for the ``*_Type`` dispatch property of a composite field."""
        return self.name.endswith("_Type")

    @property
    def is_value_storage(self) -> bool:
        """``True`` for the ``*_Base64Data`` part of a ``ХранилищеЗначения``."""
        return self.name.endswith("_Base64Data")

    @property
    def base_name(self) -> str:
        """The underlying attribute name without a 1C companion suffix."""
        for suffix in ("_Base64Data", "_Type", "_Key"):
            if self.name.endswith(suffix):
                return self.name[: -len(suffix)]
        return self.name


@dataclass(slots=True)
class NavigationProperty:
    """A navigation property linking to a related entity."""

    name: str
    relationship: str = ""
    from_role: str = ""
    to_role: str = ""


@dataclass(slots=True)
class EntityType:
    """An ``EntityType`` -- a 1C catalog, document, register record, etc."""

    name: str
    key: list[str] = field(default_factory=list)
    properties: list[Property] = field(default_factory=list)
    navigation_properties: list[NavigationProperty] = field(default_factory=list)

    def get_property(self, name: str) -> Property | None:
        for prop in self.properties:
            if prop.name == name:
                return prop
        return None

    @property
    def property_names(self) -> list[str]:
        return [p.name for p in self.properties]


@dataclass(slots=True)
class ComplexType:
    """A ``ComplexType`` -- a property bag without identity."""

    name: str
    properties: list[Property] = field(default_factory=list)


@dataclass(slots=True)
class EntitySet:
    """An ``EntitySet`` exposed by the service container."""

    name: str
    entity_type: str

    @property
    def short_type(self) -> str:
        """The entity type name without its schema namespace prefix."""
        return self.entity_type.rsplit(".", 1)[-1]


@dataclass(slots=True)
class FunctionParameter:
    name: str
    type: str
    mode: str = "In"
    nullable: bool = True


@dataclass(slots=True)
class FunctionImport:
    """A ``FunctionImport`` -- a 1C virtual table or action (Post, SliceLast...)."""

    name: str
    return_type: str | None = None
    entity_set: str | None = None
    http_method: str | None = None
    parameters: list[FunctionParameter] = field(default_factory=list)


@dataclass(slots=True)
class AssociationEnd:
    """One end of an ``Association`` (a role bound to an entity type)."""

    role: str
    type: str
    multiplicity: str = ""

    @property
    def short_type(self) -> str:
        return self.type.rsplit(".", 1)[-1]


@dataclass(slots=True)
class Association:
    """A CSDL ``Association`` -- the relationship a navigation property uses.

    1C carries the *target type* of every reference here (the ``_Key`` property
    itself is only an ``Edm.Guid``). Resolving a navigation property to its
    target therefore requires looking up its association by role.
    """

    name: str
    ends: list[AssociationEnd] = field(default_factory=list)

    def end_for_role(self, role: str) -> AssociationEnd | None:
        for end in self.ends:
            if end.role == role:
                return end
        return None


@dataclass(slots=True)
class Schema:
    namespace: str
    entity_types: dict[str, EntityType] = field(default_factory=dict)
    complex_types: dict[str, ComplexType] = field(default_factory=dict)
    entity_sets: dict[str, EntitySet] = field(default_factory=dict)
    function_imports: dict[str, FunctionImport] = field(default_factory=dict)
    associations: dict[str, Association] = field(default_factory=dict)


@dataclass(slots=True)
class Metadata:
    """The fully parsed ``$metadata`` document."""

    schemas: list[Schema] = field(default_factory=list)

    @property
    def namespace(self) -> str:
        """The primary schema namespace (``StandardODATA`` for 1C)."""
        return self.schemas[0].namespace if self.schemas else "StandardODATA"

    # -- lookups -----------------------------------------------------------

    def entity_set(self, name: str) -> EntitySet | None:
        for schema in self.schemas:
            if name in schema.entity_sets:
                return schema.entity_sets[name]
        return None

    def entity_type(self, name: str) -> EntityType | None:
        """Look up an entity type by short or namespace-qualified name."""
        short = name.rsplit(".", 1)[-1]
        for schema in self.schemas:
            if short in schema.entity_types:
                return schema.entity_types[short]
        return None

    def complex_type(self, name: str) -> ComplexType | None:
        short = name.rsplit(".", 1)[-1]
        for schema in self.schemas:
            if short in schema.complex_types:
                return schema.complex_types[short]
        return None

    def function_import(self, name: str) -> FunctionImport | None:
        for schema in self.schemas:
            if name in schema.function_imports:
                return schema.function_imports[name]
        return None

    def entity_type_for_set(self, set_name: str) -> EntityType | None:
        eset = self.entity_set(set_name)
        if eset is None:
            return None
        return self.entity_type(eset.entity_type)

    def association(self, name: str) -> Association | None:
        """Look up an association by short or namespace-qualified name."""
        short = name.rsplit(".", 1)[-1]
        for schema in self.schemas:
            if short in schema.associations:
                return schema.associations[short]
        return None

    def navigation_target(self, nav: NavigationProperty) -> str | None:
        """Resolve the target entity-type name of a navigation property.

        Returns the short type name (without the ``StandardODATA.`` prefix), or
        ``None`` when the association is absent or cannot be resolved.
        """
        assoc = self.association(nav.relationship) if nav.relationship else None
        if assoc is None:
            return None
        end = assoc.end_for_role(nav.to_role)
        if end is None:
            # Fall back to whichever end is not the originating role.
            for candidate in assoc.ends:
                if candidate.role != nav.from_role:
                    end = candidate
                    break
        return end.short_type if end is not None else None

    def entity_set_for_type(self, type_name: str) -> str | None:
        """Find the entity-set name exposing a given entity type (if any)."""
        short = type_name.rsplit(".", 1)[-1]
        for schema in self.schemas:
            for eset in schema.entity_sets.values():
                if eset.short_type == short:
                    return eset.name
        return None

    @property
    def entity_set_names(self) -> list[str]:
        names: list[str] = []
        for schema in self.schemas:
            names.extend(schema.entity_sets)
        return names


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() == "true"


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _parse_entity_type(elem: ET.Element) -> EntityType:
    et = EntityType(name=elem.get("Name", ""))
    key_elem = _find(elem, "Key")
    if key_elem is not None:
        for ref in _iter(key_elem, "PropertyRef"):
            name = ref.get("Name")
            if name:
                et.key.append(name)
    for prop in _iter(elem, "Property"):
        et.properties.append(
            Property(
                name=prop.get("Name", ""),
                type=prop.get("Type", ""),
                nullable=_parse_bool(prop.get("Nullable")),
                max_length=_parse_int(prop.get("MaxLength")),
            )
        )
    for nav in _iter(elem, "NavigationProperty"):
        et.navigation_properties.append(
            NavigationProperty(
                name=nav.get("Name", ""),
                relationship=nav.get("Relationship", ""),
                from_role=nav.get("FromRole", ""),
                to_role=nav.get("ToRole", ""),
            )
        )
    return et


def _parse_complex_type(elem: ET.Element) -> ComplexType:
    ct = ComplexType(name=elem.get("Name", ""))
    for prop in _iter(elem, "Property"):
        ct.properties.append(
            Property(
                name=prop.get("Name", ""),
                type=prop.get("Type", ""),
                nullable=_parse_bool(prop.get("Nullable")),
                max_length=_parse_int(prop.get("MaxLength")),
            )
        )
    return ct


def _get_attr(elem: ET.Element, local: str) -> str | None:
    """Get an attribute by local name, ignoring any namespace prefix.

    ``HttpMethod`` is emitted by 1C in the metadata namespace (``m:HttpMethod``),
    which ElementTree stores as ``{namespace}HttpMethod``.
    """
    value = elem.get(local)
    if value is not None:
        return value
    for key, val in elem.attrib.items():
        if _localname(key) == local:
            return val
    return None


def _parse_function_import(elem: ET.Element) -> FunctionImport:
    fi = FunctionImport(
        name=elem.get("Name", ""),
        return_type=elem.get("ReturnType"),
        entity_set=elem.get("EntitySet"),
        http_method=_get_attr(elem, "HttpMethod"),
    )
    for param in _iter(elem, "Parameter"):
        fi.parameters.append(
            FunctionParameter(
                name=param.get("Name", ""),
                type=param.get("Type", ""),
                mode=param.get("Mode", "In"),
                nullable=_parse_bool(param.get("Nullable")),
            )
        )
    return fi


def _parse_association(elem: ET.Element) -> Association:
    assoc = Association(name=elem.get("Name", ""))
    for end in _iter(elem, "End"):
        assoc.ends.append(
            AssociationEnd(
                role=end.get("Role", ""),
                type=end.get("Type", ""),
                multiplicity=end.get("Multiplicity", ""),
            )
        )
    return assoc


def _parse_schema(elem: ET.Element) -> Schema:
    schema = Schema(namespace=elem.get("Namespace", "StandardODATA"))
    for child in elem:
        local = _localname(child.tag)
        if local == "EntityType":
            et = _parse_entity_type(child)
            schema.entity_types[et.name] = et
        elif local == "ComplexType":
            ct = _parse_complex_type(child)
            schema.complex_types[ct.name] = ct
        elif local == "Association":
            assoc = _parse_association(child)
            schema.associations[assoc.name] = assoc
        elif local == "EntityContainer":
            for sub in child:
                sub_local = _localname(sub.tag)
                if sub_local == "EntitySet":
                    es = EntitySet(
                        name=sub.get("Name", ""),
                        entity_type=sub.get("EntityType", ""),
                    )
                    schema.entity_sets[es.name] = es
                elif sub_local == "FunctionImport":
                    fi = _parse_function_import(sub)
                    schema.function_imports[fi.name] = fi
    return schema


def parse_metadata(source: str | bytes) -> Metadata:
    """Parse a 1C ``$metadata`` XML document into a :class:`Metadata` model.

    Accepts the raw response body (``str`` or ``bytes``). Namespaces are
    matched by local name, so platform-version differences in namespace URIs do
    not break parsing.
    """
    if isinstance(source, str):
        root = ET.fromstring(source)
    else:
        root = ET.fromstring(source)

    # Descend to DataServices regardless of how deeply EDMX wraps it.
    data_services = _find(root, "DataServices")
    container = data_services if data_services is not None else root

    metadata = Metadata()
    for schema_elem in _iter(container, "Schema"):
        metadata.schemas.append(_parse_schema(schema_elem))

    if not metadata.schemas:
        # Some documents put Schema directly under the root.
        for schema_elem in _iter(root, "Schema"):
            metadata.schemas.append(_parse_schema(schema_elem))

    return metadata
