from app.models import Department, Equipment, EquipmentCatalog


def test_has_equipment_filter_matches_comma_separated_and_flat_department_codes(
    client, db_session, sample_site
):
    departments = [
        Department(district=1, unit=22, unit_name="Unit 22"),
        Department(district=1, unit=220, unit_name="Unit 220"),
        Department(district=2, unit=1, unit_name="Unit 1"),
        Department(district=3, unit=1, unit_name="Unit 1"),
    ]
    catalog = EquipmentCatalog(mc_code="TRK", description="Truck")
    db_session.add_all([*departments, catalog])
    db_session.flush()
    db_session.add_all([
        Equipment(
            site_id=sample_site.id,
            mc_code=catalog.mc_code,
            department_id="01-0022, 02-0001",
        ),
        Equipment(
            site_id=sample_site.id,
            mc_code=catalog.mc_code,
            department_id="030001",
        ),
    ])
    db_session.commit()

    response = client.get("/api/departments/?has_equipment=1")

    assert response.status_code == 200
    data = response.get_json()
    assert [department["code"] for department in data["items"]] == [
        "01-0022",
        "02-0001",
        "03-0001",
    ]
    assert data["meta"]["total"] == 3
