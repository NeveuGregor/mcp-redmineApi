from ..config import config
from ..models import CreateIssueRequest
from ..redmine_client import RedmineClient


async def create_issue(
    subject: str,
    description: str,
    project_id: int | None = None,
    priority_id: int = 2,
    tracker_id: int = 2,
    assigned_to_id: int | None = None,
    parent_issue_id: int | None = None,
    files: list[str] | None = None,
    estimated_hours: float | None = None,
) -> str:
    """Crée une nouvelle demande Redmine."""
    if not subject or not description:
        raise ValueError("Titre et description requis")

    request = CreateIssueRequest(
        subject=subject,
        description=description,
        project_id=project_id,
        priority_id=priority_id,
        tracker_id=tracker_id,
        assigned_to_id=assigned_to_id,
        parent_issue_id=parent_issue_id,
        files=files or [],
        estimated_hours=estimated_hours,
    )

    issue = await RedmineClient().create_issue(request)

    result = (
        "**Demande créée !**\n\n"
        f"**Numéro :** #{issue.id}\n"
        f"**Titre :** {issue.subject}\n"
        f"**Projet :** {issue.project.name}\n"
        f"**URL :** {config.redmine_url}/issues/{issue.id}\n"
    )
    if files:
        result += f"\n{len(files)} fichier(s) attaché(s)"
    return result
