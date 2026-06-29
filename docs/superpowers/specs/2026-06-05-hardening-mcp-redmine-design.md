# Design — Remise à plat / hardening du MCP Redmine

- **Date** : 2026-06-05
- **Statut** : Validé
- **Périmètre** : Hardening pur (correction + découpe + tests + doc). Aucune nouvelle
  feature API. L'enrichissement (get_issue brut, relations, notes — cf.
  `2026-05-26-enrichissement-mcp-redmine-design.md`) reste en phase suivante.
- **Objectif** : rendre l'existant solide et partageable à des collègues
  (clone + `pip install -r`).

## Contexte

Serveur MCP Redmine en Python (FastMCP). État actuel : 8 outils
(`analyze_issue`, `create_issue`, `update_issue`, `search_issues`,
`list_projects`, `list_users`, `add_time_entry`, `get_metadata`), client
`httpx` en singleton, outils en couche `dict {content|error}` re-parsée par le
serveur.

Défauts identifiés à corriger dans cette passe :

- `search_issues` / `get_issue` construisent leurs query-strings en f-strings
  → **pas d'URL-encoding** (bug réel sur sujets avec espaces/accents/`&`/`#`).
- `search_issues` n'expose pas `status_id=*` → Redmine ne renvoie que les
  issues **ouvertes** silencieusement.
- Pagination ignorée (`limit=100` codé en dur, `total_count` jamais lu) →
  troncature silencieuse au-delà de 100 projets/users.
- `attach_file` : `ALLOWED_UPLOAD_DIRS = []` par défaut ⇒ garde **désactivée**,
  lecture/upload de n'importe quel fichier du disque. Contrôle par
  `startswith` vulnérable au bypass de préfixe.
- Double couche `dict {content|error}` → `server.py` reconstruit des dicts
  d'args que les outils re-parsent (boilerplate, ~148 lignes de serveur).
- Erreurs aplaties en `Exception("...")` génériques → le modèle ne distingue
  pas 403 / 404 / 422 / réseau.
- `analyze_issue` : heuristique par mots-clés français codés en dur, fragile et
  à faible valeur (un LLM fait mieux nativement).
- `print()` pour le debug, pas de vrais tests (`test_client.py` = stub).

## Décisions

- **D1** — `analyze_issue` est **retiré** (méthode client + outil + modèles
  `IssueAnalysis`/`Complexity`). Option (c) validée.
- **D2** — Lecture d'une issue unique : **option (i)**, trou assumé. Plus
  d'outil de lecture d'issue dans cette passe ; `get_issue` brut revient en
  phase 2 (spec enrichissement). La méthode `RedmineClient.get_issue` est
  conservée (utilisée en interne par `update_issue`, et base de la phase 2).
- **D3** — Approche **B** (restructure ciblée), pas de réécriture.
- **D4** — Distribution : clone + `pip install -r requirements.txt` + `.env`.
  Pas de packaging pip ni Docker dans cette passe.
- **D5** — Tests unitaires mockés (`pytest` + `respx`), pas d'intégration.

## Architecture cible

### Structure des fichiers

```
src/
  main.py            # inchangé (def main() existe)
  config.py          # + REDMINE_UPLOAD_DIRS, + niveau de log
  errors.py          # NEW — RedmineError(status_code, message, details)
  models.py          # - IssueAnalysis, - Complexity ; reste conservé
  redmine_client.py  # HTTP + parsing SEULEMENT (heuristique retirée)
  server.py          # registration fine + décorateur @tool_handler
  tools/
    __init__.py
    create_issue.py
    update_issue.py
    search_issues.py
    list_projects.py   # renommé depuis manage_projects.py
    list_users.py
    add_time_entry.py
    get_metadata.py
tests/
  conftest.py        # fixtures respx + payloads Redmine type
  test_client.py
  test_tools.py
  test_config.py
requirements-dev.txt  # pytest, respx
```

Outils exposés : **7** après retrait d'`analyze_issue` (8 → 7) :
`create_issue`, `update_issue`, `search_issues`, `list_projects`,
`list_users`, `add_time_entry`, `get_metadata`.

### Couche outils — suppression de la double couche

- Chaque module `tools/*.py` expose une fonction **async typée** qui retourne
  du markdown (`str`) et **lève** une exception (`RedmineError` / `ValueError`)
  en cas d'erreur. Plus de dict `{content|error}`.
- `server.py` enregistre chaque outil via `@server.tool()` enveloppé d'un
  décorateur `@tool_handler` qui :
  - `await` la fonction et emballe le `str` retourné en `TextContent` ;
  - attrape `RedmineError` / `ValueError` et produit un message MCP lisible.
- Conséquence : les signatures typées du serveur sont passées directement aux
  outils → fin de la reconstruction de dicts et du re-parsing.

### Gestion d'erreurs

- `errors.py` : `RedmineError(Exception)` avec attributs `status_code: int|None`,
  `message: str`, `details: list|dict|None` (corps d'erreur Redmine, ex. 422).
- `RedmineClient._make_request` lève `RedmineError` :
  - `HTTPStatusError` → `RedmineError(status_code, ..., details=corps parsé)` ;
  - `RequestError` → `RedmineError(status_code=None, message="réseau: ...")`.
- `@tool_handler` mappe en message distinct selon 403 / 404 / 422 / réseau.
- `print()` debug → module `logging`, niveau piloté par `config.debug`.

### Corrections par construction

- **Encodage** : `search_issues` et `get_issue` passent par `params={...}`
  httpx. Plus aucune query-string concaténée à la main.
- **Statut** : `IssueSearchRequest.status_id` accepte un entier **ou** les
  littéraux `"open"`, `"closed"`, `"*"`. Transmis tel quel à Redmine.
- **Pagination** : helper interne `_get_paginated(endpoint, key, params)` qui
  suit `total_count`/`offset`.
  - `get_projects`, `get_users` : rapatrient l'intégralité.
  - `search_issues` : remonte `total_count` (le formatage outil indique
    « X affichées sur N total » si troncature).

### Sécurité `attach_file`

- Répertoires autorisés alimentés par `REDMINE_UPLOAD_DIRS` (env, liste séparée
  par `,`), exposés via `config`.
- **Liste vide ⇒ upload refusé** avec message explicite (plus de défaut
  permissif).
- Contrôle de confinement via `os.path.commonpath([real_path, allowed]) ==
  allowed` (corrige le bypass `startswith`), après `os.path.realpath`.

### Configuration

`config.py` ajoute :

- `redmine_upload_dirs: list[str]` — parsé depuis `REDMINE_UPLOAD_DIRS`
  (séparateur `,`, trim, vide par défaut).
- Le niveau de log dérive de `debug` (déjà présent).

Validateurs existants (`redmine_url`) conservés.

### Modèles

- Suppression : `IssueAnalysis`, `Complexity`.
- Conservation : tout le reste, y compris `RedmineJournal` / `journals`
  (réutilisés en phase 2).

## Tests (unitaires mockés)

- `conftest.py` : transport `respx` + payloads JSON Redmine type (issue,
  projects paginés, users, trackers, statuses, erreur 422).
- `test_client.py` :
  - construction d'URL et de `params` (vérifie l'**encodage** d'un sujet avec
    espace/accent/`&`) ;
  - parsing Pydantic des entités ;
  - mapping d'erreurs (404, 422 avec `details`, erreur réseau) → `RedmineError` ;
  - pagination (deux pages suivies via `total_count`).
- `test_tools.py` : formatage markdown des outils + chemin d'erreur via
  `@tool_handler`.
- `test_config.py` : validation d'URL (rejet sans schéma), parsing
  `REDMINE_UPLOAD_DIRS` (vide, simple, multiple).

## Distribution / partage

- `.env.example` complété : `REDMINE_URL`, `REDMINE_API_KEY`,
  `REDMINE_DEFAULT_PROJECT_ID`, `REDMINE_TIMEOUT`, `DEBUG`,
  `REDMINE_UPLOAD_DIRS`.
- `README` refondu : prérequis (Python 3.9+), `pip install -r
  requirements.txt`, copie `.env.example` → `.env`, commande
  `claude mcp add redmine ... python3 -m src.main`, liste des 7 outils,
  section dépannage.
- `pyproject.toml` : le package nommé `src` est un anti-pattern pour un
  `pip install` distribué (collision de nom), mais reste correct pour le
  workflow retenu `python3 -m src.main`. On le conserve ; le README documente
  le mode de lancement. (Renommage du package = hors périmètre, candidat
  phase ultérieure.)

## Hors périmètre (phases suivantes)

- Nouveaux outils de lecture (`get_issue` brut, relations, notes) —
  cf. spec enrichissement du 26/05.
- Enrichissement des modèles (`custom_fields`, dates, `done_ratio`…).
- Filtres de recherche avancés (dates, `sort`, `cf_X`, fulltext).
- Opérations manquantes (versions, catégories, activités, download
  d'attachments).
- Renommage du package `src`, packaging pip/Docker.
- Resources / prompts MCP, distinction read-only.

## Fichiers impactés

- `src/errors.py` (nouveau)
- `src/config.py` (modifié)
- `src/models.py` (modifié — suppressions)
- `src/redmine_client.py` (modifié — retrait analyze, encodage, pagination,
  sécurité upload, RedmineError)
- `src/server.py` (modifié — `@tool_handler`, signatures directes)
- `src/tools/analyze_issue.py` (supprimé)
- `src/tools/manage_projects.py` → `src/tools/list_projects.py` (renommé)
- `src/tools/*.py` (modifiés — retour `str`, lèvent)
- `tests/conftest.py`, `tests/test_client.py`, `tests/test_tools.py`,
  `tests/test_config.py` (nouveaux/réécrits)
- `requirements-dev.txt` (nouveau)
- `.env.example`, `README.md` (modifiés)
