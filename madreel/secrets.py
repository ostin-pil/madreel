"""Credentials: kept by the operating system, named by madreel.

A value lives in the OS credential store (Credential Manager on Windows,
Keychain on macOS, Secret Service on Linux), reached through keyring under the
service name `madreel`. The environment overrides the store, so CI and SSH
sessions never need a vault: `MADREEL_SECRET_YOUTUBE_CLIENT_ID` stands in for
`youtube-client-id`.

Nothing secret is ever written to a repository, a ledger or a log. The names
madreel uses are fixed and listed in `KNOWN`, so `madreel secret list` can say
what is missing without a manifest.
"""

import json
import os
import re

SERVICE = "madreel"

# keyring can get, set and delete a named value but cannot list a vault, so
# madreel keeps the names it has stored under a name no secret may take.
# Losing it loses the listing, never a value.
INDEX = "__index__"

NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")

KNOWN = {
    "youtube-client-id": "OAuth client id of a Desktop app in your Google Cloud project",
    "youtube-client-secret": "that client's secret",
    "youtube-api-key": "an API key of the same project, for reading public comments",
    "youtube-refresh-token": "written by `madreel track youtube --auth`; never typed",
}

# Backends that actually protect a value. keyring falls back to plain or
# obfuscated files from keyrings.alt when nothing better is installed, and says
# nothing when it does.
RECOMMENDED = (
    "keyring.backends.Windows.WinVaultKeyring",
    "keyring.backends.macOS.Keyring",
    "keyring.backends.SecretService.Keyring",
    "keyring.backends.kwallet.DBusKeyring",
    "keyring.backends.libsecret.Keyring",
)


class SecretError(Exception):
    pass


def normalise(name):
    name = (name or "").strip().lower()
    if name == INDEX or not NAME.match(name):
        raise SecretError(
            "%r is not a usable secret name; use lower-case letters, digits, "
            "dot, dash and underscore" % name
        )
    return name


def env_name(name):
    return "MADREEL_SECRET_" + re.sub(r"[.-]", "_", normalise(name)).upper()


class KeyringStore(object):
    """The operating system's credential store."""

    def __init__(self):
        try:
            import keyring
        except ImportError:
            raise SecretError(
                "keyring is not installed; reinstall madreel, or put the value "
                "in the environment"
            )
        self.keyring = keyring
        self.backend = keyring.get_keyring()

    @property
    def backend_name(self):
        kind = type(self.backend)
        return "%s.%s" % (kind.__module__, kind.__name__)

    def get(self, name):
        try:
            return self.keyring.get_password(SERVICE, name)
        except Exception as exc:
            raise SecretError(_unavailable(exc))

    def set(self, name, value):
        try:
            self.keyring.set_password(SERVICE, name, value)
        except Exception as exc:
            raise SecretError(_unavailable(exc))

    def delete(self, name):
        try:
            self.keyring.delete_password(SERVICE, name)
            return True
        except Exception as exc:
            if type(exc).__name__ == "PasswordDeleteError" or "not found" in str(exc).lower():
                return False
            raise SecretError(_unavailable(exc))


def _unavailable(exc):
    return (
        "the credential store is unavailable (%s: %s); put the value in the "
        "environment instead, or run `madreel secret doctor`"
        % (type(exc).__name__, exc)
    )


_STORE = None


def _store():
    """Built late, so a command that needs no secret never loads keyring."""
    global _STORE
    if _STORE is None:
        _STORE = KeyringStore()
    return _STORE


def use_store():
    """MADREEL_SECRET_BACKEND=env keeps every lookup to the environment."""
    return (os.environ.get("MADREEL_SECRET_BACKEND") or "").strip().lower() != "env"


def lookup(name):
    """(source, value), or (None, None). The environment wins over the store."""
    name = normalise(name)
    value = os.environ.get(env_name(name))
    if value:
        return "env", value
    if not use_store():
        return None, None
    value = _store().get(name)
    if value:
        return "store", value
    return None, None


def resolve(name):
    source, value = lookup(name)
    if value:
        return value
    raise SecretError(
        "no value for %s; set it with `madreel secret set %s`, or put it in "
        "the environment as %s" % (name, name, env_name(name))
    )


def status(name):
    try:
        source, _ = lookup(name)
    except SecretError as exc:
        return {"name": name, "source": "error", "detail": str(exc)}
    return {"name": normalise(name), "source": source or "unset", "detail": ""}


def _index(store):
    raw = store.get(INDEX)
    try:
        names = json.loads(raw) if raw else []
    except ValueError:
        names = []
    return sorted(n for n in names if isinstance(n, str))


def store_secret(name, value):
    name = normalise(name)
    if not value:
        raise SecretError("refusing to store an empty value for %s" % name)
    store = _store()
    store.set(name, value)
    names = sorted(set(_index(store) + [name]))
    store.set(INDEX, json.dumps(names))
    return name


def delete_secret(name):
    name = normalise(name)
    store = _store()
    existed = store.delete(name)
    names = [n for n in _index(store) if n != name]
    if names:
        store.set(INDEX, json.dumps(names))
    else:
        store.delete(INDEX)
    return existed


def stored_names():
    return _index(_store())


def backend_report():
    if not use_store():
        return {
            "backend": "environment only",
            "recommended": True,
            "note": "MADREEL_SECRET_BACKEND=env, so the store is not consulted",
        }
    try:
        name = _store().backend_name
    except SecretError as exc:
        return {"backend": "unavailable", "recommended": False, "note": str(exc)}
    recommended = name in RECOMMENDED
    note = "" if recommended else (
        "not a recommended backend; keyring falls back to file stores from "
        "keyrings.alt when no system vault is available, and those are not secure"
    )
    return {"backend": name, "recommended": recommended, "note": note}


def scrub(text, values):
    """Replace known secret values wherever they appear in a message."""
    if not isinstance(text, str):
        return text
    for value in values:
        if isinstance(value, str) and len(value) >= 8:
            text = text.replace(value, "[redacted]")
    return text
