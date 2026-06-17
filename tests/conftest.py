import pytest

# A trimmed but representative 1C $metadata document (CSDL v3 / EDMX 1.0),
# including Cyrillic names and the 1C suffix conventions.
SAMPLE_METADATA = """<?xml version="1.0" encoding="UTF-8"?>
<edmx:Edmx Version="1.0" xmlns:edmx="http://schemas.microsoft.com/ado/2007/06/edmx">
  <edmx:DataServices xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata"
                     m:DataServiceVersion="3.0">
    <Schema Namespace="StandardODATA"
            xmlns="http://schemas.microsoft.com/ado/2009/11/edm">
      <EntityType Name="Catalog_Товары">
        <Key>
          <PropertyRef Name="Ref_Key"/>
        </Key>
        <Property Name="Ref_Key" Type="Edm.Guid" Nullable="false"/>
        <Property Name="DataVersion" Type="Edm.String" Nullable="true"/>
        <Property Name="DeletionMark" Type="Edm.Boolean" Nullable="false"/>
        <Property Name="Description" Type="Edm.String" Nullable="false" MaxLength="150"/>
        <Property Name="Цена" Type="Edm.Double" Nullable="false"/>
        <Property Name="Поставщик_Key" Type="Edm.Guid" Nullable="true"/>
        <Property Name="РеквизитСоставной_Type" Type="Edm.String" Nullable="true"/>
        <Property Name="Файл_Base64Data" Type="Edm.String" Nullable="true"/>
        <NavigationProperty Name="Поставщик"
                            Relationship="StandardODATA.Catalog_Товары_Поставщик"
                            FromRole="Catalog_Товары" ToRole="Catalog_Поставщики"/>
      </EntityType>
      <Association Name="Catalog_Товары_Поставщик">
        <End Role="Catalog_Товары" Type="StandardODATA.Catalog_Товары" Multiplicity="*"/>
        <End Role="Catalog_Поставщики" Type="StandardODATA.Catalog_Поставщики" Multiplicity="0..1"/>
      </Association>
      <EntityType Name="InformationRegister_КурсыВалют_RecordType">
        <Key>
          <PropertyRef Name="Period"/>
          <PropertyRef Name="Валюта_Key"/>
        </Key>
        <Property Name="Period" Type="Edm.DateTime" Nullable="false"/>
        <Property Name="Валюта_Key" Type="Edm.Guid" Nullable="false"/>
        <Property Name="Курс" Type="Edm.Double" Nullable="false"/>
      </EntityType>
      <EntityContainer Name="StandardODATA" m:IsDefaultEntityContainer="true">
        <EntitySet Name="Catalog_Товары" EntityType="StandardODATA.Catalog_Товары"/>
        <EntitySet Name="InformationRegister_КурсыВалют"
                   EntityType="StandardODATA.InformationRegister_КурсыВалют_RecordType"/>
        <FunctionImport Name="SliceLast"
                        ReturnType="Collection(StandardODATA.InformationRegister_КурсыВалют_RecordType)"
                        EntitySet="InformationRegister_КурсыВалют" m:HttpMethod="GET">
          <Parameter Name="Period" Type="Edm.DateTime" Mode="In"/>
          <Parameter Name="Condition" Type="Edm.String" Mode="In" Nullable="true"/>
        </FunctionImport>
      </EntityContainer>
    </Schema>
  </edmx:DataServices>
</edmx:Edmx>
"""


@pytest.fixture
def sample_metadata_xml() -> str:
    return SAMPLE_METADATA
