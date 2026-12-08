import pytest

from app.models import Department, Site, UserRole


@pytest.mark.parametrize("role", ["district", "site", "fom"])
def test_department_mutations_require_admin_or_hq(
    app, client, db_session, monkeypatch, role
):
    site = Site(name="Test Site", latitude=34.0, longitude=-118.0)
    department = Department(district=1, unit=22, unit_name="Test Department")
    db_session.add_all([site, department])
    db_session.flush()
    user = UserRole(username="restricted-user", role=role, district=1, site_id=site.id)
    db_session.add(user)
    db_session.commit()

    monkeypatch.setitem(app.config, "OIDC_ENABLED", True)
    monkeypatch.setattr(
        "app.auth._validate_token",
        lambda token: {"sub": "restricted-user"},
    )
    headers = {"Authorization": "Bearer test-token"}
    department_url = f"/api/departments/{department.id}"

    requests = [
        client.post(
            "/api/departments/",
            json={"district": 1, "unit": 23, "unit_name": "New Department"},
            headers=headers,
        ),
        client.put(
            department_url,
            json={"unit_name": "Changed Department"},
            headers=headers,
        ),
        client.patch(
            f"{department_url}/site",
            json={"site_id": site.id},
            headers=headers,
        ),
        client.delete(department_url, headers=headers),
        client.post("/api/departments/site-mapping/import", headers=headers),
    ]

    assert [response.status_code for response in requests] == [403] * len(requests)
    assert client.get("/api/departments/").status_code == 200
    assert Department.query.count() == 1
    assert Department.query.first().unit_name == "Test Department"


@pytest.mark.parametrize("role", ["admin", "hq"])
def test_admin_and_hq_can_create_departments(app, client, db_session, monkeypatch, role):
    db_session.add(UserRole(username="authorized-user", role=role))
    db_session.commit()

    monkeypatch.setitem(app.config, "OIDC_ENABLED", True)
    monkeypatch.setattr(
        "app.auth._validate_token",
        lambda token: {"sub": "authorized-user"},
    )

    response = client.post(
        "/api/departments/",
        json={"district": 1, "unit": 22, "unit_name": "Test Department"},
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 201
