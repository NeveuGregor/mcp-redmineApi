import pytest
from pydantic import ValidationError

from src.config import RedmineConfig

_REQUIRED = {"redmine_url": "https://r.example.com", "redmine_api_key": "k"}


def test_url_must_have_scheme():
    with pytest.raises(ValidationError):
        RedmineConfig(redmine_url="r.example.com", redmine_api_key="k")


def test_url_trailing_slash_stripped():
    cfg = RedmineConfig(redmine_url="https://r.example.com/", redmine_api_key="k")
    assert cfg.redmine_url == "https://r.example.com"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("", []),
        (None, []),
        ("/srv/uploads", ["/srv/uploads"]),
        ("/a, /b ,/c", ["/a", "/b", "/c"]),
        ("  ", []),
    ],
)
def test_upload_dirs_parsing(raw, expected):
    cfg = RedmineConfig(**_REQUIRED, redmine_upload_dirs=raw)
    assert cfg.redmine_upload_dirs == expected


def test_upload_dirs_from_env(monkeypatch):
    """Régression : la variable d'env ne doit pas être parsée comme du JSON.

    Sans NoDecode, pydantic-settings lève SettingsError sur "/srv/a,/srv/b".
    """
    monkeypatch.setenv("REDMINE_UPLOAD_DIRS", "/srv/a,/srv/b")
    cfg = RedmineConfig()
    assert cfg.redmine_upload_dirs == ["/srv/a", "/srv/b"]


def test_expose_users_defaults_to_false(monkeypatch):
    """Défaut restrictif : un .env oublié ne doit pas exposer les identités."""
    monkeypatch.delenv("REDMINE_EXPOSE_USERS", raising=False)
    cfg = RedmineConfig(**_REQUIRED, _env_file=None)
    assert cfg.redmine_expose_users is False


@pytest.mark.parametrize(
    "raw,expected",
    [("true", True), ("1", True), ("false", False), ("0", False)],
)
def test_expose_users_from_env(monkeypatch, raw, expected):
    monkeypatch.setenv("REDMINE_EXPOSE_USERS", raw)
    cfg = RedmineConfig(**_REQUIRED)
    assert cfg.redmine_expose_users is expected
