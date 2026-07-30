from ..config import config
from ..models import UpdateIssueRequest
from ..redmine_client import RedmineClient


async def update_issue(
    issue_id: int,
    subject: str | None = None,
    description: str | None = None,
    status_id: int | None = None,
    priority_id: int | None = None,
    assigned_to_id: int | None = None,
    estimated_hours: float | None = None,
    notes: str | None = None,
) -> str:
    """Met à jour une issue Redmine existante."""
    if not issue_id:
        raise ValueError("ID de l'issue requis")

    update_data = UpdateIssueRequest(
        subject=subject,
        description=description,
        status_id=status_id,
        priority_id=priority_id,
        assigned_to_id=assigned_to_id,
        estimated_hours=estimated_hours,
        notes=notes,
    )

    issue = await RedmineClient().update_issue(issue_id, update_data)

    # Mode restreint : ligne omise plutôt que « Non assigné » trompeur.
    assigned_line = ""
    if config.redmine_expose_users:
        assigned = issue.assigned_to.name if issue.assigned_to else "Non assigné"
        assigned_line = f"**Assigné à :** {assigned}\n"

    return (
        f"## Issue #{issue.id} mise à jour\n\n"
        f"**Titre :** {issue.subject}\n"
        f"**Statut :** {issue.status.name}\n"
        f"**Priorité :** {issue.priority.name}\n"
        f"{assigned_line}"
        f"**Projet :** {issue.project.name}\n\n"
        "Mise à jour effectuée avec succès."
    )
