#!/usr/bin/env python3
"""
Script de smoke-test contre une instance Redmine réelle (lit .env).
Usage: python3 test_connection.py

Pour les tests unitaires (sans instance Redmine), utiliser pytest.
"""

import asyncio
import sys
from pathlib import Path

from src.config import config
from src.errors import RedmineError
from src.redmine_client import RedmineClient


def test_configuration() -> bool:
    print("🔧 Test de la configuration...")
    print(f"  ✅ URL Redmine : {config.redmine_url}")
    print(f"  ✅ Clé API : {'*' * 20 if config.redmine_api_key else '❌ NON CONFIGURÉE'}")
    print(f"  ✅ Timeout : {config.redmine_timeout}s")
    print(f"  ✅ Debug : {config.debug}")
    print(f"  ✅ Répertoires upload : {config.redmine_upload_dirs or '(aucun — upload désactivé)'}")
    identites = "exposées" if config.redmine_expose_users else "masquées (REDMINE_EXPOSE_USERS=false)"
    print(f"  ✅ Identités Redmine : {identites}")
    return bool(config.redmine_api_key)


async def test_endpoints(client: RedmineClient) -> bool:
    print("\n🌐 Test de la connexion API...")
    if not await client.test_connection():
        print("  ❌ Connexion API échouée — vérifiez URL et clé API.")
        return False
    print("  ✅ Connexion API réussie")

    print("\n🛠️  Test des endpoints...")
    endpoints = [
        ("Projets", client.get_projects()),
        ("Trackers", client.get_trackers()),
        ("Statuts", client.get_statuses()),
    ]
    # L'annuaire lève PermissionError en mode restreint : ne pas l'appeler.
    if config.redmine_expose_users:
        endpoints.append(("Utilisateurs", client.get_users()))

    for label, coro in endpoints:
        try:
            items = await coro
            print(f"  ✅ {label} : {len(items)} trouvé(s)")
        except RedmineError as e:
            print(f"  ⚠️  {label} : {e.user_message()}")
    return True


async def run() -> bool:
    print("🔍 Test du serveur MCP Redmine\n" + "=" * 40)

    if not Path(".env").exists():
        print("❌ Fichier .env non trouvé ! Copiez .env.example vers .env.")
        return False

    if not test_configuration():
        print("\n❌ Configuration incomplète.")
        return False

    client = RedmineClient()
    try:
        ok = await test_endpoints(client)
    finally:
        await client.close()

    print("\n" + "=" * 40)
    if ok:
        print("🎉 Serveur MCP Redmine prêt.")
        print(f"\n   claude mcp add redmine --scope user python3 -m src.main --cwd {Path.cwd()}")
    return ok


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(run()) else 1)
