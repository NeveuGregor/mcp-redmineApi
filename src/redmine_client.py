import asyncio
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

import httpx

from .config import config
from .errors import RedmineError
from .models import (
    RedmineIssue,
    RedmineProject,
    RedmineUser,
    RedmineTracker,
    RedmineStatus,
    RedmineTimeEntry,
    CreateIssueRequest,
    UpdateIssueRequest,
    CreateTimeEntryRequest,
    IssueSearchRequest,
)

logger = logging.getLogger("redmine_mcp")
if config.debug and not logging.getLogger().handlers:
    # stderr par défaut — surtout pas stdout, réservé au protocole MCP.
    logging.basicConfig(level=logging.DEBUG)

# Pagination Redmine : 100 est le maximum par requête.
_PAGE_SIZE = 100

# Codes HTTP transitoires : on retente. Les autres 4xx sont définitifs.
_RETRYABLE_STATUS = {429, 502, 503, 504}
# Méthodes idempotentes : seules elles sont retentées (un POST rejoué pourrait
# créer un doublon — issue, saisie de temps, upload).
_IDEMPOTENT_METHODS = {"GET", "HEAD", "PUT", "DELETE"}
# Délai de base du backoff exponentiel (secondes) : 0.5, 1, 2...
_BACKOFF_BASE = 0.5


class RedmineClient:
    _instance: Optional["RedmineClient"] = None

    def __new__(cls) -> "RedmineClient":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self.base_url = config.redmine_url
        self.api_key = config.redmine_api_key
        self.timeout = config.redmine_timeout
        self.max_retries = config.redmine_max_retries
        self.client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "X-Redmine-API-Key": self.api_key,
                "Content-Type": "application/json",
            },
            timeout=self.timeout,
        )
        self._initialized = True

    async def _make_request(
        self,
        method: str,
        endpoint: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        logger.debug("%s %s%s params=%s", method.upper(), self.base_url, endpoint, params)

        can_retry = method.upper() in _IDEMPOTENT_METHODS
        attempt = 0
        while True:
            try:
                response = await self.client.request(method, endpoint, params=params, **kwargs)
                response.raise_for_status()
                if response.status_code == 204 or not response.content:
                    return {}
                body = response.json()
                # Config lue à l'appel, pas dans __init__ : le client est un
                # singleton, une lecture par requête reste pilotable en test.
                return body if config.redmine_expose_users else _scrub(body)
            except httpx.HTTPStatusError as e:
                status = e.response.status_code
                if can_retry and status in _RETRYABLE_STATUS and attempt < self.max_retries:
                    await self._backoff(attempt, e.response)
                    attempt += 1
                    continue
                raise RedmineError(
                    message=e.response.reason_phrase or "erreur HTTP",
                    status_code=status,
                    details=self._extract_error_details(e.response),
                ) from e
            except httpx.RequestError as e:
                if can_retry and attempt < self.max_retries:
                    await self._backoff(attempt, None)
                    attempt += 1
                    continue
                raise RedmineError(message=str(e), status_code=None) from e

    async def _backoff(self, attempt: int, response: Optional[httpx.Response]) -> None:
        """Attend avant un retry : Retry-After si fourni, sinon backoff exponentiel."""
        delay = _BACKOFF_BASE * (2 ** attempt)
        if response is not None:
            retry_after = response.headers.get("Retry-After", "")
            if retry_after.isdigit():
                delay = float(retry_after)
        logger.warning("retry %d après %.1fs", attempt + 1, delay)
        await asyncio.sleep(delay)

    @staticmethod
    def _extract_error_details(response: httpx.Response) -> Optional[Any]:
        """Récupère le corps d'erreur Redmine (clé `errors` sur un 422, sinon texte).

        Scrubé comme les réponses en succès : un corps d'erreur remonte jusqu'au
        modèle via RedmineError.user_message(), l'invariant doit y tenir aussi.
        """
        try:
            body = response.json()
        except ValueError:
            return response.text or None
        if isinstance(body, dict) and "errors" in body:
            details = body["errors"]
        else:
            details = body or None
        if details is None or config.redmine_expose_users:
            return details
        return _scrub(details)

    async def _get_paginated(
        self, endpoint: str, key: str, params: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Suit `total_count`/`offset` pour rapatrier l'intégralité d'une collection."""
        collected: List[Dict[str, Any]] = []
        offset = 0
        base = dict(params or {})
        while True:
            page_params = {**base, "limit": _PAGE_SIZE, "offset": offset}
            data = await self._make_request("GET", endpoint, params=page_params)
            items = data.get(key, [])
            collected.extend(items)
            total = data.get("total_count", len(collected))
            offset += _PAGE_SIZE
            if offset >= total or not items:
                break
        return collected

    async def get_issue(self, issue_id: int) -> RedmineIssue:
        data = await self._make_request(
            "GET",
            f"/issues/{issue_id}.json",
            params={"include": "journals,attachments"},
        )
        return RedmineIssue(**data["issue"])

    async def create_issue(self, issue_data: CreateIssueRequest) -> RedmineIssue:
        project_id = issue_data.project_id or config.redmine_default_project_id
        if not project_id:
            raise ValueError("Aucun projet spécifié")

        payload: Dict[str, Any] = {
            "issue": {
                "project_id": project_id,
                "subject": issue_data.subject,
                "description": issue_data.description,
                "priority_id": issue_data.priority_id,
                "tracker_id": issue_data.tracker_id,
            }
        }

        if issue_data.assigned_to_id is not None:
            payload["issue"]["assigned_to_id"] = issue_data.assigned_to_id
        if issue_data.parent_issue_id is not None:
            payload["issue"]["parent_issue_id"] = issue_data.parent_issue_id
        if issue_data.estimated_hours is not None:
            payload["issue"]["estimated_hours"] = issue_data.estimated_hours

        data = await self._make_request("POST", "/issues.json", json=payload)
        issue = RedmineIssue(**data["issue"])

        if issue_data.files:
            for file_path in issue_data.files:
                await self.attach_file(issue.id, file_path)

        return issue

    async def get_projects(self) -> List[RedmineProject]:
        projects = await self._get_paginated("/projects.json", "projects")
        return [RedmineProject(**project) for project in projects]

    async def attach_file(self, issue_id: int, file_path: str) -> bool:
        allowed_dirs = config.redmine_upload_dirs
        if not allowed_dirs:
            raise PermissionError(
                "Upload désactivé : aucun répertoire autorisé. "
                "Définissez REDMINE_UPLOAD_DIRS pour activer l'attachement de fichiers."
            )

        real_path = os.path.realpath(file_path)
        if not any(
            os.path.commonpath([real_path, os.path.realpath(d)]) == os.path.realpath(d)
            for d in allowed_dirs
        ):
            raise PermissionError(
                f"Upload interdit : {file_path} n'est pas dans un répertoire autorisé"
            )

        if not os.path.isfile(real_path):
            raise FileNotFoundError(f"Fichier non trouvé : {file_path}")

        with open(real_path, "rb") as f:
            file_content = f.read()

        upload_response = await self.client.post(
            "/uploads.json",
            content=file_content,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Redmine-API-Key": self.api_key,
            },
            timeout=self.timeout,
        )
        try:
            upload_response.raise_for_status()
        except httpx.HTTPStatusError as e:
            raise RedmineError(
                message="échec de l'upload du fichier",
                status_code=e.response.status_code,
                details=self._extract_error_details(e.response),
            ) from e

        upload_token = upload_response.json()["upload"]["token"]
        filename = os.path.basename(real_path)

        payload = {
            "issue": {
                "uploads": [
                    {
                        "token": upload_token,
                        "filename": filename,
                        "description": f"Fichier attaché : {filename}",
                    }
                ]
            }
        }

        await self._make_request("PUT", f"/issues/{issue_id}.json", json=payload)
        return True

    async def test_connection(self) -> bool:
        try:
            await self._make_request("GET", "/projects.json", params={"limit": 1})
            return True
        except RedmineError:
            return False

    async def update_issue(self, issue_id: int, update_data: UpdateIssueRequest) -> RedmineIssue:
        payload: Dict[str, Any] = {"issue": {}}

        if update_data.subject is not None:
            payload["issue"]["subject"] = update_data.subject
        if update_data.description is not None:
            payload["issue"]["description"] = update_data.description
        if update_data.status_id is not None:
            payload["issue"]["status_id"] = update_data.status_id
        if update_data.priority_id is not None:
            payload["issue"]["priority_id"] = update_data.priority_id
        if update_data.assigned_to_id is not None:
            payload["issue"]["assigned_to_id"] = update_data.assigned_to_id
        if update_data.estimated_hours is not None:
            payload["issue"]["estimated_hours"] = update_data.estimated_hours
        if update_data.notes is not None:
            payload["issue"]["notes"] = update_data.notes

        await self._make_request("PUT", f"/issues/{issue_id}.json", json=payload)
        return await self.get_issue(issue_id)

    async def search_users(
        self, name: Optional[str] = None, limit: Optional[int] = None, offset: int = 0
    ) -> Tuple[List[RedmineUser], int]:
        """Retourne (utilisateurs, total_count global).

        `name` filtre côté Redmine (login, prénom, nom, email). `limit` borne le
        nombre rapatrié et arrête la pagination au plus tôt — on ne télécharge
        pas tout l'annuaire pour n'en afficher qu'une poignée.

        Sur `/users.json` le payload entier est une donnée personnelle : le scrub
        par clé de `_make_request` n'y peut rien, la garde est donc ici.
        """
        if not config.redmine_expose_users:
            raise PermissionError(
                "Annuaire utilisateurs désactivé (REDMINE_EXPOSE_USERS=false)"
            )

        base: Dict[str, Any] = {}
        if name:
            base["name"] = name

        collected: List[Dict[str, Any]] = []
        page_offset = offset
        total = 0
        while True:
            remaining = None if limit is None else limit - len(collected)
            if remaining is not None and remaining <= 0:
                break
            page_size = _PAGE_SIZE if remaining is None else min(_PAGE_SIZE, remaining)
            data = await self._make_request(
                "GET", "/users.json", params={**base, "limit": page_size, "offset": page_offset}
            )
            items = data.get("users", [])
            collected.extend(items)
            total = data.get("total_count", len(collected))
            page_offset += len(items)
            if page_offset >= total or not items:
                break

        return [RedmineUser(**u) for u in collected], total

    async def get_users(self) -> List[RedmineUser]:
        users, _ = await self.search_users()
        return users

    async def get_trackers(self) -> List[RedmineTracker]:
        data = await self._make_request("GET", "/trackers.json")
        return [RedmineTracker(**tracker) for tracker in data["trackers"]]

    async def get_statuses(self) -> List[RedmineStatus]:
        data = await self._make_request("GET", "/issue_statuses.json")
        return [RedmineStatus(**status) for status in data["issue_statuses"]]

    async def create_time_entry(self, time_data: CreateTimeEntryRequest) -> RedmineTimeEntry:
        payload: Dict[str, Any] = {
            "time_entry": {
                "hours": time_data.hours,
                "comments": time_data.comments,
            }
        }

        if time_data.issue_id is not None:
            payload["time_entry"]["issue_id"] = time_data.issue_id
        elif time_data.project_id is not None:
            payload["time_entry"]["project_id"] = time_data.project_id
        else:
            raise ValueError("issue_id ou project_id requis")

        if time_data.spent_on is not None:
            payload["time_entry"]["spent_on"] = time_data.spent_on.strftime("%Y-%m-%d")
        if time_data.activity_id is not None:
            payload["time_entry"]["activity_id"] = time_data.activity_id

        data = await self._make_request("POST", "/time_entries.json", json=payload)
        return RedmineTimeEntry(**data["time_entry"])

    async def get_time_entries(
        self, limit: int = 100, offset: int = 0
    ) -> List[RedmineTimeEntry]:
        data = await self._make_request(
            "GET", "/time_entries.json", params={"limit": limit, "offset": offset}
        )
        return [RedmineTimeEntry(**entry) for entry in data["time_entries"]]

    async def search_issues(
        self, search_params: IssueSearchRequest
    ) -> Tuple[List[RedmineIssue], int]:
        """Retourne (issues de la page demandée, total_count global)."""
        params: Dict[str, Any] = {
            "limit": search_params.limit,
            "offset": search_params.offset,
        }
        if search_params.project_id is not None:
            params["project_id"] = search_params.project_id
        if search_params.assigned_to_id is not None:
            params["assigned_to_id"] = search_params.assigned_to_id
        if search_params.status_id is not None:
            params["status_id"] = search_params.status_id
        if search_params.tracker_id is not None:
            params["tracker_id"] = search_params.tracker_id
        if search_params.subject is not None:
            params["subject"] = f"~{search_params.subject}"
        if search_params.custom_fields:
            for field_id, value in search_params.custom_fields.items():
                params[f"cf_{field_id}"] = value

        data = await self._make_request("GET", "/issues.json", params=params)
        issues = [RedmineIssue(**issue) for issue in data["issues"]]
        total_count = data.get("total_count", len(issues))
        return issues, total_count

    async def close(self):
        await self.client.aclose()
        RedmineClient._instance = None
        self._initialized = False


# Clés portant une identité dans les réponses Redmine : auteur d'une issue,
# assigné, rédacteur d'une note de journal, auteur d'une saisie de temps.
_PII_KEYS = frozenset({"author", "assigned_to", "user"})


def _scrub(node: Any) -> Any:
    """Retire récursivement les identités d'un corps de réponse Redmine.

    Appliqué en amont du parsing Pydantic : quand REDMINE_EXPOSE_USERS est à
    false, ces données ne doivent pas transiter dans le process, pas seulement
    ne pas s'afficher.
    """
    if isinstance(node, dict):
        return {k: _scrub(v) for k, v in node.items() if k not in _PII_KEYS}
    if isinstance(node, list):
        return [_scrub(item) for item in node]
    return node
