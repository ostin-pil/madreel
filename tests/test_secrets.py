import pytest

from madreel import secrets


def test_the_environment_wins_over_the_store(store, monkeypatch):
    store.values["youtube-client-id"] = "from-store"
    assert secrets.lookup("youtube-client-id") == ("store", "from-store")
    monkeypatch.setenv("MADREEL_SECRET_YOUTUBE_CLIENT_ID", "from-env")
    assert secrets.lookup("youtube-client-id") == ("env", "from-env")


def test_env_only_mode_never_touches_the_store(monkeypatch):
    monkeypatch.setenv("MADREEL_SECRET_BACKEND", "env")

    def boom():
        raise AssertionError("the store was reached")
    monkeypatch.setattr(secrets, "_store", boom)
    assert secrets.lookup("youtube-client-id") == (None, None)
    assert secrets.backend_report()["backend"] == "environment only"


def test_store_and_delete_keep_an_index(store):
    secrets.store_secret("youtube-client-id", "abc")
    secrets.store_secret("youtube-client-secret", "def")
    assert secrets.stored_names() == ["youtube-client-id", "youtube-client-secret"]
    assert secrets.delete_secret("youtube-client-id") is True
    assert secrets.delete_secret("youtube-client-id") is False
    assert secrets.stored_names() == ["youtube-client-secret"]
    secrets.delete_secret("youtube-client-secret")
    assert secrets.INDEX not in store.values


def test_names_are_checked(store):
    for bad in ("", "Has Space", "__index__", "../x"):
        with pytest.raises(secrets.SecretError):
            secrets.normalise(bad)
    assert secrets.env_name("youtube.client-id") == "MADREEL_SECRET_YOUTUBE_CLIENT_ID"


def test_an_empty_value_is_refused(store):
    with pytest.raises(secrets.SecretError, match="empty"):
        secrets.store_secret("x", "")


def test_resolve_says_how_to_set_a_missing_value(store):
    with pytest.raises(secrets.SecretError, match="MADREEL_SECRET_YOUTUBE_REFRESH_TOKEN"):
        secrets.resolve("youtube-refresh-token")


def test_scrub_hides_values():
    assert secrets.scrub("token abcdefgh123 failed", ["abcdefgh123", "short"]) == \
        "token [redacted] failed"


def test_the_null_backend_is_not_recommended(monkeypatch):
    report = secrets.backend_report()
    assert report["backend"] == "keyring.backends.null.Keyring"
    assert report["recommended"] is False
