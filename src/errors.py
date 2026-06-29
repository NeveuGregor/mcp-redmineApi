from typing import Any, Optional, Union


class RedmineError(Exception):
    """Erreur remontée par le client Redmine.

    Porte le code HTTP (None si erreur réseau) et, le cas échéant, le corps
    d'erreur renvoyé par l'API (ex. liste de messages de validation sur un 422).
    """

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        details: Optional[Union[list, dict]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details

    def user_message(self) -> str:
        """Message lisible destiné au modèle / à l'utilisateur MCP."""
        if self.status_code is None:
            return f"Erreur réseau Redmine : {self.message}"

        label = {
            403: "Accès refusé (403)",
            404: "Ressource introuvable (404)",
            422: "Données invalides (422)",
        }.get(self.status_code, f"Erreur API Redmine ({self.status_code})")

        detail_txt = self._format_details()
        return f"{label} : {self.message}{detail_txt}"

    def _format_details(self) -> str:
        if not self.details:
            return ""
        if isinstance(self.details, list):
            return " — " + "; ".join(str(d) for d in self.details)
        return f" — {self.details}"
