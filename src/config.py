from pathlib import Path
from typing import Annotated, List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode
from dotenv import load_dotenv

_PROJECT_DIR = Path(__file__).resolve().parent.parent
_ENV_FILE = _PROJECT_DIR / ".env"

load_dotenv(_ENV_FILE)


class RedmineConfig(BaseSettings):
    redmine_url: str
    redmine_api_key: str
    redmine_default_project_id: Optional[int] = None
    redmine_timeout: int = 30
    # Tentatives de retry sur erreurs transitoires (429, 5xx, réseau). 0 = aucune.
    redmine_max_retries: int = 2
    # NoDecode : empêche pydantic-settings de parser la variable d'env comme du
    # JSON ; notre validateur ci-dessous gère la chaîne séparée par des virgules.
    redmine_upload_dirs: Annotated[List[str], NoDecode] = []
    # Expose les identités Redmine (auteur, assigné, rédacteur de note, annuaire).
    # false par défaut : à n'activer que si le LLM cible est souverain (IA locale).
    redmine_expose_users: bool = False
    debug: bool = False

    @field_validator("redmine_url")
    def validate_url(cls, v):
        if not v.startswith(("http://", "https://")):
            raise ValueError("URL Redmine doit commencer par http:// ou https://")
        return v.rstrip("/")

    @field_validator("redmine_upload_dirs", mode="before")
    def parse_upload_dirs(cls, v):
        """Accepte une chaîne séparée par des virgules depuis l'environnement."""
        if v is None or v == "":
            return []
        if isinstance(v, str):
            return [part.strip() for part in v.split(",") if part.strip()]
        return v

    model_config = {"env_file": str(_ENV_FILE), "case_sensitive": False, "extra": "ignore"}


config = RedmineConfig()
