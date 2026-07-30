from ..config import config
from ..redmine_client import RedmineClient


async def get_issue(issue_id: int) -> str:
    """Récupère le détail complet d'une issue par son id.

    Contrairement à search_issues (résumé), renvoie la description, les
    métadonnées (avancement, dates, version...), les pièces jointes et
    l'historique des notes (journaux).
    """
    issue = await RedmineClient().get_issue(issue_id)

    lines = [
        f"## #{issue.id} : {issue.subject}\n",
        f"**Projet** : {issue.project.name}",
    ]
    if issue.tracker:
        lines.append(f"**Tracker** : {issue.tracker.name}")
    lines.append(f"**Statut** : {issue.status.name}")
    lines.append(f"**Priorité** : {issue.priority.name}")
    # En mode restreint la ligne disparaît : écrire « Non assigné » alors que
    # l'information est seulement masquée induirait le modèle en erreur.
    if config.redmine_expose_users:
        assigned = issue.assigned_to.name if issue.assigned_to else "Non assigné"
        lines.append(f"**Assigné à** : {assigned}")
    if issue.author:
        lines.append(f"**Auteur** : {issue.author.name or issue.author.id}")
    if issue.category:
        lines.append(f"**Catégorie** : {issue.category.name}")
    if issue.fixed_version:
        lines.append(f"**Version cible** : {issue.fixed_version.name}")
    if issue.parent:
        lines.append(f"**Demande parente** : #{issue.parent.id}")
    if issue.done_ratio is not None:
        lines.append(f"**Avancement** : {issue.done_ratio} %")
    if issue.start_date:
        lines.append(f"**Début** : {issue.start_date:%Y-%m-%d}")
    if issue.due_date:
        lines.append(f"**Échéance** : {issue.due_date:%Y-%m-%d}")
    if issue.estimated_hours is not None:
        lines.append(f"**Estimé** : {issue.estimated_hours} h")
    if issue.spent_hours is not None:
        lines.append(f"**Passé** : {issue.spent_hours} h")
    lines.append(f"**Créée le** : {issue.created_on:%Y-%m-%d %H:%M}")
    lines.append(f"**Mise à jour** : {issue.updated_on:%Y-%m-%d %H:%M}")

    rendered_cf = [
        cf for cf in (issue.custom_fields or []) if cf.value not in (None, "", [])
    ]
    if rendered_cf:
        lines.append("\n### Champs personnalisés\n")
        for cf in rendered_cf:
            val = ", ".join(cf.value) if isinstance(cf.value, list) else cf.value
            lines.append(f"- **{cf.name or cf.id}** (#{cf.id}) : {val}")

    if issue.description:
        lines.append(f"\n### Description\n\n{issue.description}")

    if issue.attachments:
        lines.append("\n### Pièces jointes\n")
        for a in issue.attachments:
            size = f" ({a.filesize} o)" if a.filesize is not None else ""
            url = f" — {a.content_url}" if a.content_url else ""
            lines.append(f"- {a.filename}{size}{url}")

    notes = [j for j in (issue.journals or []) if j.notes]
    if notes:
        lines.append("\n### Historique\n")
        for j in notes:
            signature = f"**{j.user.name or j.user.id}** — " if j.user else ""
            lines.append(f"{signature}{j.created_on:%Y-%m-%d %H:%M}\n{j.notes}\n")

    return "\n".join(lines)
