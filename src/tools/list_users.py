from ..redmine_client import RedmineClient


async def list_users(name: str | None = None, limit: int | None = None) -> str:
    """Liste les utilisateurs Redmine.

    name filtre côté serveur (login, prénom, nom, email). limit borne le nombre
    rapatrié (par défaut : tous). Le filtrage évite de télécharger tout l'annuaire.
    """
    users, total = await RedmineClient().search_users(name=name, limit=limit)

    if not users:
        return "## Utilisateurs\n\nAucun utilisateur trouvé"

    if len(users) < total:
        header = f"## Utilisateurs ({len(users)} affichés sur {total})\n\n"
    else:
        header = f"## Utilisateurs ({len(users)} trouvés)\n\n"

    lines = []
    for user in users:
        mail_info = f" - {user.mail}" if user.mail else ""
        lines.append(f"**{user.id}** : {user}{mail_info}")
    return header + "\n".join(lines)
