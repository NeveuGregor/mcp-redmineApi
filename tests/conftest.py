import pytest

from src.config import config
from src.redmine_client import RedmineClient

BASE = config.redmine_url


@pytest.fixture(autouse=True)
def reset_client():
    """Repart d'un client neuf à chaque test (le client est un singleton)."""
    RedmineClient._instance = None
    yield
    RedmineClient._instance = None


def make_issue(issue_id: int = 1, subject: str = "Sujet test", assigned: bool = True) -> dict:
    issue = {
        "id": issue_id,
        "subject": subject,
        "description": "Une description",
        "status": {"id": 1, "name": "Nouveau"},
        "priority": {"id": 2, "name": "Normale"},
        "project": {"id": 10, "name": "Projet test"},
        "created_on": "2026-01-01T10:00:00Z",
        "updated_on": "2026-01-02T10:00:00Z",
        "journals": [],
    }
    if assigned:
        issue["assigned_to"] = {"id": 5, "name": "Alice"}
    return issue


@pytest.fixture
def sample_issue():
    return make_issue()


@pytest.fixture
def projects_payload():
    return {
        "projects": [
            {"id": 1, "name": "Projet A", "description": "desc A"},
            {"id": 2, "name": "Projet B", "description": None},
        ],
        "total_count": 2,
        "offset": 0,
        "limit": 100,
    }


@pytest.fixture(autouse=True)
def restrict_users(monkeypatch):
    """Épingle le mode restreint : les tests ne dépendent pas du .env local."""
    monkeypatch.setattr(config, "redmine_expose_users", False)


@pytest.fixture
def expose_users(restrict_users, monkeypatch):
    """Bascule en mode identités exposées (cible : IA locale souveraine).

    Dépend de restrict_users pour garantir l'ordre : cette bascule doit être
    appliquée après l'épinglage autouse, pas avant.
    """
    monkeypatch.setattr(config, "redmine_expose_users", True)
