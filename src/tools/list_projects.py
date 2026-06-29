from ..redmine_client import RedmineClient


async def list_projects() -> str:
    """Liste tous les projets Redmine accessibles."""
    projects = await RedmineClient().get_projects()

    if not projects:
        return "## Projets Redmine\n\nAucun projet accessible"

    project_list = "\n".join(
        f"- **{p.name}** (ID : {p.id}) - {p.description or 'Pas de description'}"
        for p in projects
    )
    return f"## Projets Redmine ({len(projects)})\n\n{project_list}"
