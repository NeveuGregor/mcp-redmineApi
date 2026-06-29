from ..redmine_client import RedmineClient

# Au-delà, l'affichage des utilisateurs alourdit inutilement les métadonnées.
_USERS_DISPLAY_CAP = 50


async def get_metadata() -> str:
    """Récupère les métadonnées Redmine (trackers, statuts, utilisateurs)."""
    client = RedmineClient()

    trackers = await client.get_trackers()
    statuses = await client.get_statuses()
    users = await client.get_users()

    result = "## Métadonnées Redmine\n\n### Trackers\n"
    for tracker in trackers:
        result += f"**{tracker.id}** : {tracker.name}\n"

    result += "\n### Statuts\n"
    for status in statuses:
        result += f"**{status.id}** : {status.name}\n"

    shown = users[:_USERS_DISPLAY_CAP]
    if len(shown) < len(users):
        result += f"\n### Utilisateurs ({len(shown)} affichés sur {len(users)})\n"
    else:
        result += f"\n### Utilisateurs ({len(users)})\n"
    for user in shown:
        result += f"**{user.id}** : {user.name}\n"

    return result
