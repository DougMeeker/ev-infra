from types import SimpleNamespace

from app.auth import _load_user_role, get_user_role
from app.models import UserRole
from app.services import directory_service
from app.services.directory_service import DirectoryLookupError


def test_list_roles_includes_names_from_directory(client, db_session, monkeypatch):
    db_session.add_all([
        UserRole(username="s158584", role="hq"),
        UserRole(username="unknown", role="admin"),
    ])
    db_session.commit()
    monkeypatch.setattr(
        "app.routes.admin_routes.lookup_user_names",
        lambda usernames: {
            "s158584": {"first_name": "William", "last_name": "Meeker"},
        },
    )

    response = client.get("/api/admin/roles")

    assert response.status_code == 200
    roles = {role["username"]: role for role in response.get_json()}
    assert roles["s158584"]["first_name"] == "William"
    assert roles["s158584"]["last_name"] == "Meeker"
    assert roles["unknown"]["first_name"] is None
    assert roles["unknown"]["last_name"] is None


def test_directory_lookup_searches_samaccountname(app, monkeypatch):
    observed = {}

    class FakeConnection:
        result = {"result": 0}
        entries = [
            SimpleNamespace(entry_attributes_as_dict={
                "sAMAccountName": ["s158584"],
                "givenName": ["William"],
                "sn": ["Meeker"],
            })
        ]

        def __init__(self, server, **kwargs):
            observed["bind_dn"] = kwargs["user"]

        def search(self, **kwargs):
            observed["search_filter"] = kwargs["search_filter"]
            observed["attributes"] = kwargs["attributes"]
            return True

        def unbind(self):
            return True

    monkeypatch.setattr(directory_service, "Server", lambda *args, **kwargs: object())
    monkeypatch.setattr(directory_service, "Connection", FakeConnection)

    with app.app_context():
        app.config.update({
            "LDAP_LOOKUP_ENABLED": True,
            "LDAP_URL": "ldaps://directory.example.gov:636",
            "LDAP_BIND_DN": "CN=reader,DC=example,DC=gov",
            "LDAP_BIND_PASSWORD": "test-password",
            "LDAP_BASE_DN": "DC=example,DC=gov",
        })
        names = directory_service.lookup_user_names(["s158584"])

    assert observed["bind_dn"] == "CN=reader,DC=example,DC=gov"
    assert "sAMAccountName=s158584" in observed["search_filter"]
    assert observed["attributes"] == ["sAMAccountName", "givenName", "sn"]
    assert names == {
        "s158584": {"first_name": "William", "last_name": "Meeker"},
    }


def test_list_roles_reports_directory_failure(client, db_session, monkeypatch):
    db_session.add(UserRole(username="s158584", role="hq"))
    db_session.commit()

    def fail_lookup(usernames):
        raise DirectoryLookupError("directory unavailable")

    monkeypatch.setattr("app.routes.admin_routes.lookup_user_names", fail_lookup)

    response = client.get("/api/admin/roles")

    assert response.status_code == 503
    assert response.get_json()["error"] == "Failed to retrieve user names from Active Directory."


def test_role_lookup_accepts_samaccountname_claim(app, db_session):
    role = UserRole(username="s158584", role="admin")
    db_session.add(role)
    db_session.commit()

    with app.test_request_context("/api/auth/me"):
        from flask import g

        g.user_claims = {
            "sub": "66fe0ccd-7f2c-4d7b-b1a5-ea68ff2f92ec",
            "preferred_username": "S158584",
        }
        _load_user_role()

        assert get_user_role().id == role.id


def test_role_lookup_prefers_exact_subject_over_samaccountname(app, db_session):
    subject_role = UserRole(username="66fe0ccd-7f2c-4d7b-b1a5-ea68ff2f92ec", role="hq")
    account_role = UserRole(username="s158584", role="admin")
    db_session.add_all([subject_role, account_role])
    db_session.commit()

    with app.test_request_context("/api/auth/me"):
        from flask import g

        g.user_claims = {
            "sub": subject_role.username,
            "preferred_username": "s158584",
        }
        _load_user_role()

        assert get_user_role().id == subject_role.id
