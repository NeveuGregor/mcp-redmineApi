import httpx
import pytest
import respx

from src.errors import RedmineError
from src.redmine_client import RedmineClient
from src.server import RedmineMCPServer, tool_handler
from src.tools.add_time_entry import add_time_entry
from src.tools.create_issue import create_issue
from src.tools.get_issue import get_issue
from src.tools.get_metadata import get_metadata
from src.tools.list_users import list_users
from src.tools.search_issues import search_issues
from src.tools.update_issue import update_issue
from tests.conftest import BASE, make_issue


# --- Formatage des outils ---------------------------------------------------

@respx.mock
async def test_create_issue_formats_markdown():
    respx.post(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(201, json={"issue": make_issue(42, "Nouveau truc")})
    )

    out = await create_issue(subject="Nouveau truc", description="desc", project_id=10)

    assert "Demande créée" in out
    assert "#42" in out
    assert f"{BASE}/issues/42" in out


@respx.mock
async def test_get_issue_shows_details_and_attachments():
    issue = make_issue(7, "Bug critique")
    issue.update({
        "tracker": {"id": 1, "name": "Anomalie"},
        "done_ratio": 40,
        "due_date": "2026-07-01",
        "fixed_version": {"id": 3, "name": "v2.0"},
        "attachments": [
            {"id": 1, "filename": "trace.log", "filesize": 1234,
             "content_url": f"{BASE}/attachments/download/1/trace.log"}
        ],
        "journals": [
            {"id": 1, "notes": "Reproduit en prod", "created_on": "2026-01-03T09:00:00Z",
             "user": {"id": 5, "name": "Alice"}}
        ],
    })
    respx.get(f"{BASE}/issues/7.json").mock(
        return_value=httpx.Response(200, json={"issue": issue})
    )

    out = await get_issue(7)

    assert "#7 : Bug critique" in out
    assert "Anomalie" in out
    assert "40 %" in out
    assert "v2.0" in out
    assert "trace.log" in out
    assert "Reproduit en prod" in out
    # mode restreint (défaut) : la note reste, la signature tombe
    assert "Alice" not in out


@respx.mock
async def test_get_issue_renders_custom_fields():
    issue = make_issue(8, "Avec champs perso")
    issue["custom_fields"] = [
        {"id": 5, "name": "Origine", "value": "Support"},
        {"id": 12, "name": "Mots-clés", "value": ["santé", "public"]},
        {"id": 99, "name": "Vide", "value": ""},
    ]
    respx.get(f"{BASE}/issues/8.json").mock(
        return_value=httpx.Response(200, json={"issue": issue})
    )

    out = await get_issue(8)

    assert "Origine" in out and "Support" in out and "#5" in out
    assert "santé, public" in out
    assert "Vide" not in out  # valeur vide masquée


@respx.mock
async def test_search_filters_by_custom_field():
    route = respx.get(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(200, json={"issues": [make_issue(1)], "total_count": 1})
    )

    await search_issues(custom_fields={"5": "Support"})

    assert route.calls.last.request.url.params["cf_5"] == "Support"


@respx.mock
async def test_search_shows_truncation_note():
    respx.get(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(
            200, json={"issues": [make_issue(1)], "total_count": 50}
        )
    )

    out = await search_issues(limit=1)

    assert "sur 50" in out


@respx.mock
async def test_list_users_caps_display(expose_users):
    # Redmine respecte limit : 3 renvoyés, total_count global = 10.
    users = [{"id": i, "name": f"U{i}"} for i in range(3)]
    respx.get(f"{BASE}/users.json").mock(
        return_value=httpx.Response(200, json={"users": users, "total_count": 10})
    )

    out = await list_users(limit=3)

    assert "3 affichés sur 10" in out
    assert "U0" in out and "U9" not in out


@respx.mock
async def test_list_users_passes_name_filter(expose_users):
    route = respx.get(f"{BASE}/users.json").mock(
        return_value=httpx.Response(200, json={"users": [{"id": 1, "name": "Alice"}], "total_count": 1})
    )

    await list_users(name="alic")

    assert route.calls.last.request.url.params["name"] == "alic"


# --- Conversion d'erreurs via tool_handler ----------------------------------

async def test_handler_converts_redmine_error():
    async def boom():
        raise RedmineError("introuvable", status_code=404)

    assert await tool_handler(boom)() == "Ressource introuvable (404) : introuvable"


async def test_handler_converts_value_error():
    async def boom():
        raise ValueError("champ requis")

    assert await tool_handler(boom)() == "Erreur : champ requis"


async def test_create_issue_validation_raises():
    with pytest.raises(ValueError):
        await create_issue(subject="", description="")


# --- Chemin protocole MCP (call_tool) ---------------------------------------

def _first_text(call_tool_result) -> str:
    """call_tool renvoie (list[TextContent], structured) — extrait le markdown."""
    content = call_tool_result[0] if isinstance(call_tool_result, tuple) else call_tool_result
    return content[0].text


@respx.mock
async def test_call_tool_str_to_textcontent():
    """Vérifie la conversion str -> TextContent par FastMCP (le seam du lot 2)."""
    respx.get(f"{BASE}/projects.json").mock(
        return_value=httpx.Response(200, json={"projects": [], "total_count": 0})
    )

    result = await RedmineMCPServer().server.call_tool("list_projects", {})

    assert "Projets Redmine" in _first_text(result)


@respx.mock
async def test_call_tool_error_surfaces_as_content():
    """Une erreur API doit ressortir comme contenu lisible via le protocole."""
    respx.get(f"{BASE}/issues.json").mock(return_value=httpx.Response(404, text="nope"))

    result = await RedmineMCPServer().server.call_tool("search_issues", {"subject": "x"})

    assert "404" in _first_text(result)


# --- Retry sur erreurs transitoires -----------------------------------------

@respx.mock
async def test_make_request_retries_on_503(monkeypatch):
    """Un 503 transitoire est retenté ; le succès suivant est renvoyé."""
    async def _no_sleep(*a, **k):
        return None

    monkeypatch.setattr("src.redmine_client.asyncio.sleep", _no_sleep)
    route = respx.get(f"{BASE}/issues/5.json").mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, json={"issue": make_issue(5, "Repris")}),
        ]
    )

    out = await get_issue(5)

    assert "#5 : Repris" in out
    assert route.call_count == 2


@respx.mock
async def test_post_not_retried(monkeypatch):
    """Un POST (create) n'est jamais rejoué : risque de doublon."""
    async def _no_sleep(*a, **k):
        return None

    monkeypatch.setattr("src.redmine_client.asyncio.sleep", _no_sleep)
    route = respx.post(f"{BASE}/issues.json").mock(return_value=httpx.Response(503))

    with pytest.raises(RedmineError):
        await create_issue(subject="x", description="y", project_id=1)
    assert route.call_count == 1


@respx.mock
async def test_make_request_no_retry_on_404(monkeypatch):
    """Un 404 est définitif : aucune nouvelle tentative."""
    async def _no_sleep(*a, **k):
        return None

    monkeypatch.setattr("src.redmine_client.asyncio.sleep", _no_sleep)
    route = respx.get(f"{BASE}/issues/9.json").mock(return_value=httpx.Response(404))

    with pytest.raises(RedmineError):
        await get_issue(9)
    assert route.call_count == 1


# --- Sécurité attach_file ---------------------------------------------------

async def test_attach_refused_when_no_allowed_dirs():
    """REDMINE_UPLOAD_DIRS vide => upload refusé (pas de défaut permissif)."""
    with pytest.raises(PermissionError):
        await RedmineClient().attach_file(1, "/etc/passwd")


async def test_attach_prefix_bypass_blocked(monkeypatch):
    """/tmp/allow ne doit pas autoriser /tmp/allow-evil (bypass startswith)."""
    from src.redmine_client import config as client_config

    monkeypatch.setattr(client_config, "redmine_upload_dirs", ["/tmp/allow"])
    with pytest.raises(PermissionError):
        await RedmineClient().attach_file(1, "/tmp/allow-evil/secret.txt")


# --- Exposition des identités : rendu des outils -----------------------------

@respx.mock
async def test_get_issue_omits_assignee_when_restricted():
    """Ni le nom, ni un « Non assigné » qui ferait croire à une issue libre."""
    respx.get(f"{BASE}/issues/7.json").mock(
        return_value=httpx.Response(200, json={"issue": make_issue(7)})
    )

    out = await get_issue(7)

    assert "Assigné à" not in out
    assert "Non assigné" not in out
    assert "Alice" not in out


@respx.mock
async def test_get_issue_shows_assignee_when_exposed(expose_users):
    respx.get(f"{BASE}/issues/7.json").mock(
        return_value=httpx.Response(200, json={"issue": make_issue(7)})
    )

    out = await get_issue(7)

    assert "**Assigné à** : Alice" in out


@respx.mock
async def test_get_issue_says_unassigned_only_when_exposed(expose_users):
    """« Non assigné » reste légitime : l'issue l'est réellement."""
    respx.get(f"{BASE}/issues/7.json").mock(
        return_value=httpx.Response(
            200, json={"issue": make_issue(7, assigned=False)}
        )
    )

    out = await get_issue(7)

    assert "Non assigné" in out


@respx.mock
async def test_search_issues_omits_assignee_when_restricted():
    respx.get(f"{BASE}/issues.json").mock(
        return_value=httpx.Response(
            200, json={"issues": [make_issue(1)], "total_count": 1}
        )
    )

    out = await search_issues()

    assert "Alice" not in out
    assert "Non assigné" not in out


@respx.mock
async def test_update_issue_omits_assignee_when_restricted():
    """assigned_to_id reste utilisable en écriture même sans lecture d'identité."""
    respx.put(f"{BASE}/issues/7.json").mock(return_value=httpx.Response(204))
    respx.get(f"{BASE}/issues/7.json").mock(
        return_value=httpx.Response(200, json={"issue": make_issue(7)})
    )

    out = await update_issue(7, assigned_to_id=5, notes="ok")

    assert "mise à jour" in out
    assert "Assigné à" not in out
    assert "Alice" not in out


@respx.mock
async def test_add_time_entry_survives_scrub():
    """Régression : entry.user.name plantait sur un user scrubé."""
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

    out = await add_time_entry(hours=2.5, comments="Analyse", issue_id=12)

    assert "2.5h" in out
    assert "Utilisateur" not in out
    assert "Alice" not in out


def _metadata_routes():
    respx.get(f"{BASE}/trackers.json").mock(
        return_value=httpx.Response(200, json={"trackers": [{"id": 1, "name": "Anomalie"}]})
    )
    respx.get(f"{BASE}/issue_statuses.json").mock(
        return_value=httpx.Response(
            200, json={"issue_statuses": [{"id": 1, "name": "Nouveau"}]}
        )
    )
    return respx.get(f"{BASE}/users.json").mock(
        return_value=httpx.Response(
            200, json={"users": [{"id": 5, "name": "Alice"}], "total_count": 1}
        )
    )


@respx.mock
async def test_get_metadata_omits_directory_when_restricted():
    users_route = _metadata_routes()

    out = await get_metadata()

    assert "Anomalie" in out and "Nouveau" in out
    assert "Utilisateurs" not in out
    # l'annuaire n'est même pas demandé à Redmine
    assert not users_route.called


@respx.mock
async def test_get_metadata_includes_directory_when_exposed(expose_users):
    _metadata_routes()

    out = await get_metadata()

    assert "Utilisateurs" in out
    assert "Alice" in out


# --- Exposition des identités : enregistrement des outils --------------------

async def test_list_users_not_registered_when_restricted():
    tools = await RedmineMCPServer().server.list_tools()

    names = {t.name for t in tools}
    assert "list_users" not in names
    assert len(tools) == 7


async def test_list_users_registered_when_exposed(expose_users):
    tools = await RedmineMCPServer().server.list_tools()

    names = {t.name for t in tools}
    assert "list_users" in names
    assert len(tools) == 8
