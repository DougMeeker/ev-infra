"""Active Directory lookups used to enrich admin role assignments."""

import ssl
from urllib.parse import urlparse

from flask import current_app
from ldap3 import Connection, NONE, Server, Tls
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars


class DirectoryLookupError(RuntimeError):
    """Raised when an enabled directory lookup cannot be completed."""


def _attribute_value(attributes, name):
    value = attributes.get(name.casefold())
    if isinstance(value, list):
        value = value[0] if value else None
    return str(value).strip() if value is not None else ""


def lookup_user_names(usernames):
    """Return first and last names keyed by case-folded sAMAccountName."""
    identifiers = list(dict.fromkeys(username.strip() for username in usernames if username and username.strip()))
    if not identifiers or not current_app.config.get("LDAP_LOOKUP_ENABLED"):
        return {}

    url = current_app.config.get("LDAP_URL", "")
    bind_dn = current_app.config.get("LDAP_BIND_DN", "")
    bind_password = current_app.config.get("LDAP_BIND_PASSWORD", "")
    base_dn = current_app.config.get("LDAP_BASE_DN", "")
    timeout = current_app.config.get("LDAP_CONNECT_TIMEOUT", 5)
    try:
        parsed_url = urlparse(url)
        port = parsed_url.port if parsed_url.port is not None else 636
    except ValueError as exc:
        raise DirectoryLookupError("Active Directory lookup has an invalid LDAPS URL.") from exc
    if (
        parsed_url.scheme != "ldaps"
        or not parsed_url.hostname
        or not 1 <= port <= 65535
        or not bind_dn
        or not bind_password
        or not base_dn
    ):
        raise DirectoryLookupError("Active Directory lookup is enabled but its LDAPS settings are incomplete.")

    connection = None
    names = {}
    try:
        server = Server(
            parsed_url.hostname,
            port=port,
            use_ssl=True,
            tls=Tls(validate=ssl.CERT_REQUIRED),
            get_info=NONE,
            connect_timeout=timeout,
        )
        connection = Connection(
            server,
            user=bind_dn,
            password=bind_password,
            auto_bind=True,
            receive_timeout=timeout,
        )
        for offset in range(0, len(identifiers), 50):
            batch = identifiers[offset:offset + 50]
            account_filters = "".join(
                f"(sAMAccountName={escape_filter_chars(username)})"
                for username in batch
            )
            search_filter = f"(&(objectCategory=person)(objectClass=user)(|{account_filters}))"
            search_succeeded = connection.search(
                search_base=base_dn,
                search_filter=search_filter,
                attributes=["sAMAccountName", "givenName", "sn"],
            )
            result_code = (connection.result or {}).get("result", 0)
            if not search_succeeded or result_code != 0:
                raise DirectoryLookupError(
                    f"Active Directory search failed with result code {result_code}."
                )

            for entry in connection.entries:
                attributes = {
                    key.casefold(): value
                    for key, value in entry.entry_attributes_as_dict.items()
                }
                account_name = _attribute_value(attributes, "sAMAccountName")
                if account_name:
                    names[account_name.casefold()] = {
                        "first_name": _attribute_value(attributes, "givenName"),
                        "last_name": _attribute_value(attributes, "sn"),
                    }
    except LDAPException as exc:
        raise DirectoryLookupError("Could not retrieve names from Active Directory.") from exc
    finally:
        if connection is not None:
            connection.unbind()

    return names
