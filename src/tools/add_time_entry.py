from datetime import datetime

from ..models import CreateTimeEntryRequest
from ..redmine_client import RedmineClient


async def add_time_entry(
    hours: float,
    comments: str,
    issue_id: int | None = None,
    project_id: int | None = None,
    spent_on: str | None = None,
    activity_id: int | None = None,
) -> str:
    """Ajoute une entrée de temps à Redmine (sur une issue ou un projet)."""
    if not hours or not comments:
        raise ValueError("Heures et commentaires requis")

    parsed_spent_on = None
    if spent_on:
        try:
            parsed_spent_on = datetime.strptime(spent_on, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Format de date invalide (attendu : YYYY-MM-DD)")

    time_data = CreateTimeEntryRequest(
        issue_id=issue_id,
        project_id=project_id,
        hours=float(hours),
        comments=comments,
        spent_on=parsed_spent_on,
        activity_id=activity_id,
    )

    entry = await RedmineClient().create_time_entry(time_data)

    return (
        "## Entrée de temps créée\n\n"
        f"**ID :** {entry.id}\n"
        f"**Heures :** {entry.hours}h\n"
        f"**Commentaires :** {entry.comments}\n"
        f"**Date :** {entry.spent_on.strftime('%Y-%m-%d')}\n"
        f"**Utilisateur :** {entry.user.name}\n"
        f"**Projet :** {entry.project.name}\n\n"
        "Entrée créée avec succès."
    )
