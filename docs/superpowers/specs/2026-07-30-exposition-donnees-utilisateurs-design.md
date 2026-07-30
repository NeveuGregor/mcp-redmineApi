# Design — Exposition paramétrable des identités Redmine

- **Date** : 2026-07-30
- **Statut** : Validé
- **Périmètre** : rendre paramétrable l'exposition des identités Redmine (auteur,
  assigné, rédacteur de note, annuaire) au lieu de la retirer en dur.
- **Objectif** : un même serveur MCP utilisable avec une IA locale souveraine
  (identités exposées) ou avec un LLM distant (identités masquées), sans
  bifurcation de code.

## Contexte

Le serveur expose aujourd'hui 8 outils et renvoie les identités Redmine sans
condition : `RedmineIssue.author` / `assigned_to`, `RedmineJournal.user`,
`RedmineTimeEntry.user`, plus l'outil `list_users` et la section annuaire de
`get_metadata`.

Une passe de durcissement du 22/07/2026 avait supprimé ces éléments **en dur**
(retrait du modèle `RedmineUser`, de `get_users()`, de `list_users`). Ce travail
n'a jamais été commité et vivait dans une copie de travail séparée
(`script/Mcp/mcp-redmineApi`, remote obsolète). Il n'est pas repris tel quel :
le retrait dur est inadapté, parce que le critère réel n'est pas « ces données
sont sensibles » mais « à qui les envoie-t-on ». Face à une IA locale, les
identités sont légitimes et utiles au diagnostic. Face à un LLM distant, elles
ne doivent pas quitter le poste.

Le diff du 22/07 sert donc de **liste de référence de ce qu'il faut rendre
paramétrable**, pas de code à porter. Base de travail : la copie publiée
(`script/Github/mcp-redmineApi`), qui est celle que lance réellement le serveur
MCP configuré.

### Trois catégories distinctes

Le diff du 22/07 mélangeait trois choses de classes de risque différentes :

1. **Champs incidents** — identités qui voyagent avec une donnée demandée pour
   autre chose (`author`, `assigned_to` sur une issue ; `user` sur une note ou
   une saisie de temps).
2. **Énumération d'annuaire** — `list_users` et la section utilisateurs de
   `get_metadata` : dump PII en masse, sans lien avec une demande précise.
3. **Entrées côté écriture** — `assigned_to_id` sur `create_issue` /
   `update_issue`. Le refactor du 22/07 les avait laissées en place, à raison.

## Décisions

- **D1** — Un **unique booléen** `REDMINE_EXPOSE_USERS`, `false` par défaut. Le
  besoin est binaire (IA locale souveraine vs LLM distant) ; un enum de niveaux
  ou un second bouton pour l'annuaire seraient de la sur-ingénierie sans besoin
  concret.
- **D2** — Filtrage en **couche client / parsing**, pas en couche formatage. Les
  identités ne doivent pas *transiter* dans le process, pas seulement ne pas
  s'afficher. Un seul point de contrôle, garantie par construction.
- **D3** — Implémentation par **scrub récursif dans `_make_request`**, et non par
  scrub explicite dans chaque méthode de parsing (5 sites à maintenir, garde
  oubliée par défaut sur toute méthode future) ni par validator Pydantic (planque
  la garde sécurité dans les modèles, couple les tests à la config globale, et ne
  couvre pas l'annuaire).
- **D4** — Quand le flag est à `false`, `list_users` n'est **pas enregistré**
  côté protocole MCP. Le LLM ne voit jamais l'outil : pas de tentative, pas de
  refus à expliquer, pas de schéma facturé. Contrepartie assumée : la liste
  d'outils varie selon l'environnement (7 ou 8), à documenter.
- **D5** — Les **entrées côté écriture sont conservées** dans les deux modes. Le
  modèle peut assigner à l'utilisateur 42 sans qu'on lui dise qui est 42.
- **D6** — Défaut **restrictif**. Un clone frais ou un `.env` oublié ne fuit pas.
  Conséquence assumée : le serveur actuellement en service change de
  comportement ; il faudra `REDMINE_EXPOSE_USERS=true` pour retrouver l'existant.

## Architecture

### Configuration

`src/config.py` — un champ, lu par pydantic-settings depuis l'environnement :

```python
# Expose les identités Redmine (auteur, assigné, rédacteur de note, annuaire).
# false par défaut : à n'activer que si le LLM cible est souverain (IA locale).
redmine_expose_users: bool = False
```

### Couche client — point de contrôle unique

```python
_PII_KEYS = frozenset({"author", "assigned_to", "user"})

def _scrub(node):
    """Retire récursivement les identités des corps de réponse Redmine."""
    if isinstance(node, dict):
        return {k: _scrub(v) for k, v in node.items() if k not in _PII_KEYS}
    if isinstance(node, list):
        return [_scrub(item) for item in node]
    return node
```

Appelé dans `_make_request` juste après `response.json()`, conditionné à
`not config.redmine_expose_users`. La config est lue **au moment de l'appel** et
non dans `__init__` : le client est un singleton, une lecture à la requête permet
de basculer le flag en test sans reconstruire l'instance.

Couvre par construction toute méthode de lecture présente ou future, y compris la
réponse des `POST` / `PUT` que `create_issue` et `update_issue` reparsent.

`_extract_error_details` lit `response.json()` sur la réponse portée par
l'exception, hors du chemin de `_make_request` : ce corps remonte au modèle via
`RedmineError.user_message()` et est donc scrubé lui aussi. Sans ça, l'invariant
« aucune identité ne transite » ne tiendrait que sur les réponses en succès.

### Couche client — annuaire

Un scrub par clé est inopérant sur `/users.json` : le payload entier est PII.
Garde en amont dans `search_users` :

```python
if not config.redmine_expose_users:
    raise PermissionError(
        "Annuaire utilisateurs désactivé (REDMINE_EXPOSE_USERS=false)"
    )
```

`PermissionError` par cohérence avec la garde `attach_file` existante, déjà
attrapée par `tool_handler`. `get_users()` délègue à `search_users` et hérite de
la garde. C'est une défense en profondeur : avec D4 ces chemins sont déjà morts
côté protocole.

### Modèles

Deux champs aujourd'hui requis casseraient le parsing au premier scrub :

- `RedmineJournal.user: RedmineUser` → `Optional[RedmineUser] = None`
- `RedmineTimeEntry.user: RedmineUser` → `Optional[RedmineUser] = None`

`RedmineIssue.author` / `assigned_to` sont déjà `Optional`. `RedmineUser` est
conservé : il sert quand le flag est actif.

`CreateIssueRequest.assigned_to_id` et `UpdateIssueRequest.assigned_to_id` sont
inchangés (D5).

### Enregistrement des outils

`src/server.py` — `_TOOLS` construit conditionnellement :

```python
_TOOLS = [create_issue, get_issue, update_issue, search_issues,
          list_projects, add_time_entry, get_metadata]
if config.redmine_expose_users:
    _TOOLS.append(list_users)
```

### Couche outils — sites impactés

Le scrub met des champs à `None` que le code de rendu ne prévoit pas. Deux
plantages francs et trois affichages devenus faux :

| Site | Problème | Correction |
|---|---|---|
| `add_time_entry.py` | `entry.user.name` → `AttributeError` | ligne conditionnée |
| `get_issue.py` (historique) | `j.user.name or j.user.id` → `AttributeError` | signature omise, note conservée |
| `get_issue.py` (« Assigné à ») | affiche « Non assigné » alors que masqué | ligne omise |
| `search_issues.py` | idem, en suffixe de ligne | segment omis |
| `update_issue.py` | idem | ligne omise |

Règle de rendu : en mode restreint, la ligne ou le segment **disparaît**. Écrire
« Non assigné » quand l'information est simplement masquée est faux et
trompeur pour le modèle. « Non assigné » reste légitime quand le flag est actif
et que l'issue n'est réellement pas assignée.

`get_metadata.py` : l'appel `get_users()` et la section annuaire passent sous le
flag. Le cap d'affichage `_USERS_DISPLAY_CAP` reste utile quand le flag est actif.

## Tests

Prérequis : `pip install -r requirements-dev.txt` (`pytest`, `respx`) — absents
de l'environnement avant cette passe.

- `test_config.py` : défaut `False` ; parsing `"true"` / `"1"`.
- `test_client.py` : payload issue portant `author`, `assigned_to` et
  `journals[].user` → champs absents flag off, présents flag on ; récursivité
  vérifiée sur les journaux imbriqués ; `search_users` lève `PermissionError`
  flag off.
- `test_tools.py` : `get_issue` sans ligne « Assigné à » flag off ;
  `add_time_entry` et le rendu de l'historique ne plantent pas ; `get_metadata`
  sans section annuaire ; `RedmineMCPServer` enregistre 7 outils flag off et 8
  flag on.

## Documentation

- `.env.example` : `REDMINE_EXPOSE_USERS=false` commenté.
- `README.md` et `README.fr.md` : la variable, et le fait que la liste d'outils
  varie (7 ou 8). Au passage, `get_issue` n'y était documenté dans aucune des
  deux langues (dérive depuis son ajout) — corrigé puisque la section est
  réécrite.
- `CLAUDE.md` du dépôt : la liste d'outils mentionne `list_users` sans condition ;
  ajout d'une section expliquant que la garde vit en couche client, pour éviter
  qu'une passe ultérieure « corrige » un assigné manquant côté formatage.
- `test_connection.py` : le smoke-test appelle `get_users()` sans condition et
  meurt sur le `PermissionError` en mode restreint (il n'attrape que
  `RedmineError`). L'appel passe sous le flag.

Cette spec supersède `2026-06-05-hardening-mcp-redmine-design.md`, qui liste
encore `list_users` comme exposé inconditionnellement.

## Hors périmètre

- **`custom_fields` et descriptions** : peuvent contenir des noms de clients, ne
  sont pas filtrés. Une description *est* la charge utile du diagnostic ; la
  filtrer viderait l'outil de son intérêt.
- **`details` de journaux** (ancienne/nouvelle valeur d'`assigned_to_id`) : non
  parsés par les modèles actuels, donc rien ne transite. À réexaminer si on les
  ajoute.
- Toute autre catégorie PII (emails dans les descriptions, pièces jointes).

## Fichiers impactés

- `src/config.py` (modifié)
- `src/models.py` (modifié — deux champs passés `Optional`)
- `src/redmine_client.py` (modifié — `_scrub`, garde `search_users`)
- `src/server.py` (modifié — enregistrement conditionnel)
- `src/tools/get_metadata.py`, `get_issue.py`, `search_issues.py`,
  `update_issue.py`, `add_time_entry.py` (modifiés)
- `tests/conftest.py` (modifié — fixtures `restrict_users` / `expose_users`)
- `tests/test_config.py`, `tests/test_client.py`, `tests/test_tools.py`
  (modifiés)
- `test_connection.py` (modifié — appel annuaire sous flag)
- `.env.example`, `README.md`, `README.fr.md`, `CLAUDE.md` (modifiés)

## Note d'implémentation

`RedmineAttachment` ne déclare pas `author` alors que Redmine le renvoie sur
chaque pièce jointe : pydantic ignore la clé, le scrub ne casse donc rien de ce
côté. Un test couvre le cas pour que ça reste vrai si le modèle s'enrichit.

`_TOOLS` était un tuple de corps de classe, évalué à l'import. La condition
d'enregistrement est placée dans `setup_tools()` et non dans le corps de classe :
sinon la décision serait figée au chargement du module, dépendante de l'ordre des
imports et non testable sans `importlib.reload`.
