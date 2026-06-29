# Design — Enrichissement MCP Redmine

**Date :** 2026-05-26  
**Statut :** Validé  

## Contexte

Le serveur MCP Redmine dispose de 8 outils (analyze_issue, create_issue, update_issue, search_issues, list_projects, list_users, add_time_entry, get_metadata). Deux axes d'amélioration ont été identifiés et validés :

1. **Nouveaux outils de lecture** — accès direct à la description, aux relations et aux notes d'une issue sans passer par l'analyse automatique
2. **Robustesse de get_metadata** — éviter les appels API répétitifs pour des données quasi-statiques

---

## Périmètre

### Hors périmètre

- Aucune modification des outils d'écriture existants (create_issue, update_issue, add_time_entry)
- Pas de recherche textuelle full-text
- Pas de gestion de versions/jalons

---

## Section 1 — 3 nouveaux outils de lecture

### 1.1 `get_issue(issue_id: int)`

**Objectif :** retourner uniquement la description d'une issue, pour fournir du contexte à Claude Code sans bruit.

**Appel API :** `GET /issues/{id}.json`

**Sortie :**
```
## Issue #42

**Titre :** [sujet]

### Description
[description brute]
```

**Cas d'erreur :** issue introuvable (404), droits insuffisants (403), timeout.

---

### 1.2 `get_issue_relations(issue_id: int)`

**Objectif :** lister les issues liées pour comprendre les dépendances.

**Appel API :** `GET /issues/{id}.json?include=relations`

**Nouveau modèle `RedmineRelation` :**
```python
class RedmineRelation(BaseModel):
    id: int
    issue_id: int
    issue_to_id: int
    relation_type: str  # relates, blocks, blocked_by, duplicates, copied_from, copied_to
    delay: Optional[int] = None
```

**Sortie :**
```
## Relations de l'issue #42

- **blocks** → #45
- **relates** → #38
```

Si aucune relation : message explicite "Aucune relation."

---

### 1.3 `get_issue_notes(issue_id: int)`

**Objectif :** lister les commentaires/notes pour avoir l'historique de discussion.

**Appel API :** `GET /issues/{id}.json?include=journals`

**Filtrage :** seuls les journaux avec `notes` non vide sont retournés (les changements de champs sans commentaire sont ignorés).

**Sortie :**
```
## Notes de l'issue #42 (3 notes)

### [2026-05-10] Jean Dupont
Premier commentaire...

### [2026-05-15] Marie Martin
Deuxième commentaire...
```

Si aucune note : message explicite "Aucune note."

---

### 1.4 Méthode interne partagée dans `redmine_client.py`

Les 3 outils s'appuient sur une méthode interne :

```python
async def get_issue(self, issue_id: int, include: list[str] = []) -> RedmineIssue:
    url = f"/issues/{issue_id}.json"
    if include:
        url += f"?include={','.join(include)}"
    data = await self._make_request("GET", url)
    return RedmineIssue(**data["issue"])
```

- `get_issue` tool → `include=[]`
- `get_issue_relations` tool → `include=["relations"]`
- `get_issue_notes` tool → `include=["journals"]`

Le modèle `RedmineIssue` est étendu avec `relations: Optional[List[RedmineRelation]] = []`.

---

## Section 2 — Métadonnées statiques + appels parallèles

### 2.1 Variables `.env`

Trois nouvelles variables **optionnelles** dans `.env` (et `.env.example`) :

```
# Métadonnées statiques (évite les appels API à chaque get_metadata)
# Format : id:nom,id:nom,...
REDMINE_TRACKERS=1:Bug,2:Feature,3:Support
REDMINE_STATUSES=1:Nouveau,2:En cours,7:Résolu
REDMINE_PRIORITIES=2:Normale,3:Haute,4:Urgente
```

### 2.2 Parsing dans `config.py`

```python
redmine_trackers: Optional[str] = None
redmine_statuses: Optional[str] = None
redmine_priorities: Optional[str] = None

@staticmethod
def parse_metadata_var(raw: str) -> list[dict]:
    """Parse '1:Bug,2:Feature' → [{'id': 1, 'name': 'Bug'}, ...]"""
    result = []
    for item in raw.split(","):
        parts = item.strip().split(":", 1)
        if len(parts) == 2 and parts[0].isdigit():
            result.append({"id": int(parts[0]), "name": parts[1]})
    return result
```

### 2.3 Logique dans `get_metadata_tool`

Cascade en 3 niveaux :

1. **Config complète** (les 3 vars définies) → retour immédiat depuis config, **0 appel API**
2. **Config partielle** → `asyncio.gather` uniquement sur les vars manquantes
3. **Config absente** → `asyncio.gather` sur les 3 endpoints en parallèle

```python
import asyncio

async def get_metadata_tool(arguments):
    client = RedmineClient()
    tasks = {}

    trackers = config.parse_metadata_var(config.redmine_trackers) if config.redmine_trackers else None
    statuses = config.parse_metadata_var(config.redmine_statuses) if config.redmine_statuses else None
    priorities = config.parse_metadata_var(config.redmine_priorities) if config.redmine_priorities else None

    if trackers is None:
        tasks["trackers"] = client.get_trackers()
    if statuses is None:
        tasks["statuses"] = client.get_statuses()
    if priorities is None:
        tasks["priorities"] = client.get_priorities()

    if tasks:
        results = await asyncio.gather(*tasks.values())
        resolved = dict(zip(tasks.keys(), results))
        if trackers is None:
            trackers = resolved["trackers"]
        if statuses is None:
            statuses = resolved["statuses"]
        if priorities is None:
            priorities = resolved["priorities"]

    # ... formatage du résultat
```

**Note :** `get_priorities()` est une nouvelle méthode à ajouter dans `redmine_client.py` (`GET /enumerations/priorities.json`).

Les **utilisateurs** continuent d'être fetchés depuis l'API (ils changent fréquemment, pas de var statique prévue). L'appel `client.get_users()` est inclus dans le `asyncio.gather` final aux côtés des calls non-couverts par la config. La sortie de `get_metadata` enrichit donc les données actuelles : trackers + statuts + priorités (static ou API) + utilisateurs (toujours API).

---

## Fichiers impactés

| Fichier | Modification |
|---|---|
| `src/models.py` | Ajout `RedmineRelation`, extension `RedmineIssue` |
| `src/config.py` | Ajout 3 vars optionnelles + méthode `parse_metadata_var` |
| `src/redmine_client.py` | Refacto `get_issue` avec `include`, ajout `get_priorities` |
| `src/tools/get_issue.py` | Nouveau |
| `src/tools/get_issue_relations.py` | Nouveau |
| `src/tools/get_issue_notes.py` | Nouveau |
| `src/tools/get_metadata.py` | Refacto avec cascade config + asyncio.gather |
| `src/server.py` | Enregistrement des 3 nouveaux outils |
| `.env.example` | Ajout des 3 nouvelles vars commentées |

---

## Non-régression

- Les 8 outils existants ne sont pas modifiés fonctionnellement
- `analyze_issue` continue d'appeler l'ancienne méthode `get_issue` avec `include=journals,attachments` — à migrer vers la nouvelle signature interne
