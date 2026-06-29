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
async def test_get_issue_parses_entity():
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
