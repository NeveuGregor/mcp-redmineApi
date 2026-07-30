import functools

from mcp.server.fastmcp import FastMCP

from .config import config
from .errors import RedmineError
from .tools.add_time_entry import add_time_entry
from .tools.create_issue import create_issue
from .tools.get_issue import get_issue
from .tools.get_metadata import get_metadata
from .tools.list_projects import list_projects
from .tools.list_users import list_users
from .tools.search_issues import search_issues
from .tools.update_issue import update_issue


def tool_handler(fn):
    """Centralise la gestion d'erreurs : convertit les exceptions en message lisible.

    Les outils retournent du markdown (str) et lèvent en cas d'erreur ;
    FastMCP convertit la chaîne retournée en TextContent.
    """

    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except RedmineError as e:
            return e.user_message()
        except (ValueError, PermissionError, FileNotFoundError) as e:
            return f"Erreur : {e}"

    return wrapper


class RedmineMCPServer:
    _TOOLS = (
        create_issue,
        get_issue,
        update_issue,
        search_issues,
        list_projects,
        add_time_entry,
        get_metadata,
    )
    # Annuaire : enregistré seulement si REDMINE_EXPOSE_USERS est actif. Non
    # enregistré, l'outil n'apparaît pas dans tools/list — le modèle ne peut
    # pas l'appeler et n'a pas à se voir refuser quoi que ce soit.
    _USER_TOOLS = (list_users,)

    def __init__(self):
        self.server = FastMCP("redmine-mcp")
        self.setup_tools()

    def setup_tools(self):
        tools = self._TOOLS
        if config.redmine_expose_users:
            tools += self._USER_TOOLS
        for fn in tools:
            self.server.tool()(tool_handler(fn))

    def run(self):
        self.server.run(transport="stdio")
