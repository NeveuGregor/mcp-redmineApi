import httpx
import pytest
import respx

from src.errors import RedmineError
from src.models import IssueSearchRequest
from src.redmine_client import RedmineClient
from tests.conftest import BASE, make_issue


@respx.mock
async def test_search_encodes_special_chars():
    """Un sujet avec espaces/& ne doit pas casser la query (régression f-string)."""
    route = respx.get(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(200, json={"issues": [], "total_count": 0})
    )

    await RedmineClient().search_issues(IssueSearchRequest(subject="a & b é"))

    request = route.calls.last.request
    # httpx décode les params : ils doivent round-tripper intacts, dans UN seul param.
    assert request.url.params["subject"] == "~a & b é"
    assert "&" not in request.url.params.get("project_id", "")
    # encodage effectif présent dans la query brute
    assert "%26" in str(request.url) or "%20" in str(request.url)


@respx.mock
async def test_search_status_wildcard_passthrough():
    route = respx.get(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(200, json={"issues": [], "total_count": 0})
    )

    await RedmineClient().search_issues(IssueSearchRequest(status_id="*"))

    assert route.calls.last.request.url.params["status_id"] == "*"


@respx.mock
async def test_search_returns_total_count():
    respx.get(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(
            200, json={"issues": [make_issue(1)], "total_count": 42}
        )
    )

    issues, total = await RedmineClient().search_issues(IssueSearchRequest(limit=1))

    assert len(issues) == 1
    assert total == 42


@respx.mock
async def test_get_issue_parses_entity(expose_users):
    respx.get(f"{BASE}/issues/7.json").mock(
        return_value=httpx.Response(200, json={"issue": make_issue(7, "Bug critique")})
    )

    issue = await RedmineClient().get_issue(7)

    assert issue.id == 7
    assert issue.subject == "Bug critique"
    assert issue.status.name == "Nouveau"
    assert issue.assigned_to.name == "Alice"


@respx.mock
async def test_error_404_maps_to_redmine_error():
    respx.get(f"{BASE}/issues/999.json").mock(
        return_value=httpx.Response(404, text="Not Found")
    )

    with pytest.raises(RedmineError) as exc:
        await RedmineClient().get_issue(999)

    assert exc.value.status_code == 404


@respx.mock
async def test_error_422_carries_details():
    respx.post(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(422, json={"errors": ["Sujet obligatoire"]})
    )
    from src.models import CreateIssueRequest

    with pytest.raises(RedmineError) as exc:
        await RedmineClient().create_issue(
            CreateIssueRequest(subject="x", description="y", project_id=1)
        )

    assert exc.value.status_code == 422
    assert exc.value.details == ["Sujet obligatoire"]
    assert "Sujet obligatoire" in exc.value.user_message()


@respx.mock
async def test_network_error_maps_to_redmine_error():
    respx.get(f"{BASE}/issues/1.json").mock(side_effect=httpx.ConnectError("boom"))

    with pytest.raises(RedmineError) as exc:
        await RedmineClient().get_issue(1)

    assert exc.value.status_code is None


@respx.mock
async def test_pagination_follows_total_count():
    """get_projects doit suivre total_count sur plusieurs pages."""
    page1 = {
        "projects": [{"id": i, "name": f"P{i}"} for i in range(100)],
        "total_count": 150,
        "offset": 0,
        "limit": 100,
    }
    page2 = {
        "projects": [{"id": i, "name": f"P{i}"} for i in range(100, 150)],
        "total_count": 150,
        "offset": 100,
        "limit": 100,
    }
    respx.get(f"{BASE}/projects.json").mock(
        side_effect=[
            httpx.Response(200, json=page1),
            httpx.Response(200, json=page2),
        ]
    )

    projects = await RedmineClient().get_projects()

    assert len(projects) == 150


def _issue_with_identities() -> dict:
    """Issue portant les trois formes d'identité renvoyées par Redmine."""
    return {
        "id": 12,
        "subject": "Plantage à l'import",
        "description": "Trace jointe",
        "status": {"id": 1, "name": "Nouveau"},
        "priority": {"id": 2, "name": "Normale"},
        "project": {"id": 10, "name": "Projet test"},
        "created_on": "2026-01-01T10:00:00Z",
        "updated_on": "2026-01-02T10:00:00Z",
        "author": {"id": 3, "name": "Bob", "mail": "bob@example.com"},
        "assigned_to": {"id": 5, "name": "Alice", "mail": "alice@example.com"},
        "journals": [
            {
                "id": 100,
                "notes": "Reproduit sur la préprod",
                "created_on": "2026-01-03T10:00:00Z",
                "user": {"id": 7, "name": "Carol", "mail": "carol@example.com"},
            }
        ],
        # Redmine renvoie un `author` sur chaque pièce jointe : le scrub le
        # retire, la pièce jointe elle-même doit survivre.
        "attachments": [
            {
                "id": 200,
                "filename": "trace.log",
                "filesize": 1024,
                "author": {"id": 3, "name": "Bob"},
            }
        ],
    }


@respx.mock
async def test_get_issue_scrubs_identities():
    """Mode restreint : aucune identité ne doit atteindre les modèles."""
    respx.get(f"{BASE}/issues/12.json").mock(
        return_value=httpx.Response(200, json={"issue": _issue_with_identities()})
    )

    issue = await RedmineClient().get_issue(12)

    assert issue.author is None
    assert issue.assigned_to is None
    # récursivité : l'identité imbriquée dans un journal tombe aussi
    assert issue.journals[0].user is None


@respx.mock
async def test_scrub_preserves_diagnostic_payload():
    """Le scrub ne doit retirer que les identités, pas la donnée utile."""
    respx.get(f"{BASE}/issues/12.json").mock(
        return_value=httpx.Response(200, json={"issue": _issue_with_identities()})
    )

    issue = await RedmineClient().get_issue(12)

    assert issue.subject == "Plantage à l'import"
    assert issue.description == "Trace jointe"
    assert issue.status.name == "Nouveau"
    assert issue.project.name == "Projet test"
    assert issue.journals[0].notes == "Reproduit sur la préprod"
    assert issue.attachments[0].filename == "trace.log"
    assert issue.attachments[0].filesize == 1024


@respx.mock
async def test_get_issue_keeps_identities_when_exposed(expose_users):
    respx.get(f"{BASE}/issues/12.json").mock(
        return_value=httpx.Response(200, json={"issue": _issue_with_identities()})
    )

    issue = await RedmineClient().get_issue(12)

    assert issue.author.name == "Bob"
    assert issue.assigned_to.name == "Alice"
    assert issue.journals[0].user.name == "Carol"


@respx.mock
async def test_search_users_refused_when_restricted():
    """L'annuaire n'est pas couvrable par un scrub par clé : garde en amont."""
    route = respx.get(f"{BASE}/users.json").mock(
        return_value=httpx.Response(200, json={"users": [], "total_count": 0})
    )

    with pytest.raises(PermissionError, match="REDMINE_EXPOSE_USERS"):
        await RedmineClient().search_users()

    # la requête ne doit même pas partir
    assert not route.called


@respx.mock
async def test_search_users_allowed_when_exposed(expose_users):
    respx.get(f"{BASE}/users.json").mock(
        return_value=httpx.Response(
            200,
            json={
                "users": [{"id": 5, "name": "Alice", "mail": "alice@example.com"}],
                "total_count": 1,
            },
        )
    )

    users, total = await RedmineClient().search_users()

    assert total == 1
    assert users[0].mail == "alice@example.com"


@respx.mock
async def test_time_entry_user_absent_when_restricted():
    """RedmineTimeEntry.user était requis : le scrub casserait le parsing."""
    from src.models import CreateTimeEntryRequest

    respx.post(f"{BASE}/time_entries.json").mock(
        return_value=httpx.Response(
            201,
            json={
                "time_entry": {
                    "id": 1,
                    "project": {"id": 10, "name": "Projet test"},
                    "user": {"id": 5, "name": "Alice"},
                    "hours": 2.5,
                    "comments": "Analyse",
                    "spent_on": "2026-01-05",
                    "created_on": "2026-01-05T10:00:00Z",
                    "updated_on": "2026-01-05T10:00:00Z",
                }
            },
        )
    )

    entry = await RedmineClient().create_time_entry(
        CreateTimeEntryRequest(issue_id=12, hours=2.5, comments="Analyse")
    )

    assert entry.user is None
    assert entry.hours == 2.5


@respx.mock
async def test_error_body_is_scrubbed():
    """Un corps d'erreur remonte au modèle : il passe aussi par le scrub."""
    respx.get(f"{BASE}/issues/13.json").mock(
        return_value=httpx.Response(
            422, json={"errors": {"assigned_to": {"id": 5, "name": "Alice"}}}
        )
    )

    with pytest.raises(RedmineError) as exc:
        await RedmineClient().get_issue(13)

    assert "Alice" not in str(exc.value.details)
    assert "Alice" not in exc.value.user_message()
