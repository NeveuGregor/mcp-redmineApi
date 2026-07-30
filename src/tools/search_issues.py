from ..config import config
from ..models import IssueSearchRequest
from ..redmine_client import RedmineClient


async def search_issues(
    project_id: int | None = None,
    assigned_to_id: int | None = None,
    status_id: int | str | None = None,
    tracker_id: int | None = None,
    subject: str | None = None,
    custom_fields: dict[str, str] | None = None,
    limit: int = 25,
    offset: int = 0,
) -> str:
    """Recherche des issues (demandes) selon des critères.

    Par défaut Redmine ne renvoie que les issues ouvertes. Passer status_id à
    "open", "closed" ou "*" (toutes), ou un id de statut précis.

    custom_fields filtre par champ personnalisé via son id : {"5": "Support"}
    cible le champ perso #5 = "Support" (les ids sont visibles dans get_issue).
    """
    search_params = IssueSearchRequest(
        project_id=project_id,
        assigned_to_id=assigned_to_id,
        status_id=status_id,
        tracker_id=tracker_id,
        subject=subject,
        custom_fields=custom_fields,
        limit=limit,
        offset=offset,
    )

    issues, total_count = await RedmineClient().search_issues(search_params)

    if not issues:
        return "## Recherche d'issues\n\nAucune issue trouvée avec ces critères"

    shown = len(issues)
    if total_count > shown or offset:
        header = f"## Recherche d'issues ({shown} affichées sur {total_count} au total)\n\n"
    else:
        header = f"## Recherche d'issues ({shown} trouvées)\n\n"

    lines = []
    for issue in issues:
        # Mode restreint : segment omis plutôt que « Non assigné » trompeur.
        if config.redmine_expose_users:
            assigned = f" - {issue.assigned_to.name}" if issue.assigned_to else " - Non assigné"
        else:
            assigned = ""
        lines.append(
            f"**#{issue.id}** : {issue.subject}\n"
            f"{issue.status.name} - {issue.priority.name}{assigned}\n"
            f"{issue.project.name}\n"
        )
    return header + "\n".join(lines)
