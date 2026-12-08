from io import BytesIO

import pytest

from app.models import Department, EquipmentCatalog, EquipmentUsage, Site
from app.routes.fleet_routes import find_best_site


@pytest.mark.parametrize(
    "department_code",
    ["07-1234", "071234", "7-1234", "71234", "07 - 1234"],
)
def test_find_best_site_matches_equivalent_department_code_formats(
    db_session, sample_site, department_code
):
    db_session.add(
        Department(district=7, unit=1234, unit_name="Test Department", site=sample_site)
    )
    db_session.commit()

    site, confidence = find_best_site(
        "", "", None, None, department_code, sites=[sample_site]
    )

    assert site == sample_site
    assert confidence == 0.99


@pytest.mark.parametrize(
    ("query", "expected_errors"),
    [("", 25), ("&all_errors=1", 30)],
)
def test_four_import_can_return_all_errors(
    client, db_session, query, expected_errors
):
    rows = ["EQID,DIST,DEPT ID,MC"]
    rows.extend(f"{equipment_id},07,07-1234," for equipment_id in range(1, 31))
    csv_file = BytesIO("\n".join(rows).encode("utf-8"))

    response = client.post(
        f"/api/fleet/four/import?dry_run=1{query}",
        data={"file": (csv_file, "report.csv")},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["skipped"] == 30
    assert len(result["errors"]) == expected_errors


@pytest.mark.parametrize(
    ("header", "row", "expected_usage"),
    [
        (
            "EQID,DIST,DEPT ID,MC,YEAR,MONTH,GPS DAYS USED,GPS MILES,GPS ENG HRS",
            "7014640,01,01-0001,00107,2026,10,22,443,22",
            [(2026, 10, 443)],
        ),
        (
            "EQID,DIST,DEPT ID,PROGRAM,UNIT,MC,MC DESCRIPTION,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "CALENDAR DAYS,FA DOWN DAYS,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "CALENDAR DAYS,FA DOWN DAYS,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS,"
            "Month,Year,GPS DAYS USED,GPS MILES,GPS ENG HRS",
            "7014640,01,01-0001,ADMIN,AUTOMOTIVE,00107,SEDAN,"
            "October,2026,22,443,22,September,2026,21,431,22,"
            "August,2026,21,441,22,July,2026,23,429,23,"
            "June,2026,22,395,22,May,2026,20,355,18,"
            "April,2026,21,372,19,March,2026,21,349,17,"
            "February,2026,19,336,17,January,2026,20,338,17,"
            "December,2025,22,373,19,November,2025,17,300,15",
            [
                (2025, 11, 300),
                (2025, 12, 373),
                (2026, 1, 338),
                (2026, 2, 336),
                (2026, 3, 349),
                (2026, 4, 372),
                (2026, 5, 355),
                (2026, 6, 395),
                (2026, 7, 429),
                (2026, 8, 441),
                (2026, 9, 431),
                (2026, 10, 443),
            ],
        ),
    ],
)
def test_four_import_upserts_usage_for_numeric_and_named_months(
    client, db_session, sample_site, header, row, expected_usage
):
    db_session.add_all(
        [
            Department(
                district=1, unit=1, unit_name="Test Department", site=sample_site
            ),
            EquipmentCatalog(mc_code="00107", description="Test vehicle"),
        ]
    )
    db_session.commit()

    response = client.post(
        "/api/fleet/four/import",
        data={
            "file": (BytesIO(f"{header}\n{row}\n".encode("utf-8")), "report.csv")
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    result = response.get_json()
    assert result["usage_upserted"] == len(expected_usage)
    assert result["usage_rows_detected"] == len(expected_usage)
    actual_usage = [
        (usage.year, usage.month, usage.miles)
        for usage in db_session.query(EquipmentUsage).order_by(
            EquipmentUsage.year, EquipmentUsage.month
        )
    ]
    assert actual_usage == sorted(expected_usage)


def test_find_best_site_keeps_department_match_ahead_of_coordinates(
    db_session, sample_site
):
    db_session.add(
        Department(district=7, unit=1234, unit_name="Test Department", site=sample_site)
    )
    coordinate_site = Site(name="Coordinate Site", latitude=0, longitude=0)
    db_session.add(coordinate_site)
    db_session.commit()

    site, confidence = find_best_site(
        "", "", 0, 0, "07-1234", sites=[sample_site, coordinate_site]
    )

    assert site == sample_site
    assert confidence == 0.99
