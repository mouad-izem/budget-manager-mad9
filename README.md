# Budget Manager MAD

[![CI](https://github.com/VOTRE-UTILISATEUR/budget-manager-mad/actions/workflows/ci.yml/badge.svg)](https://github.com/VOTRE-UTILISATEUR/budget-manager-mad/actions)
![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-green)

Gestionnaire de budget personnel en **dirhams marocains (MAD)** : base **SQLite**, **ligne de commande**, **tableau de bord web**, tests automatisés, **Docker** et **CI GitHub Actions**.
Aucune dépendance externe (bibliothèque standard Python uniquement) et aucune donnée à télécharger.

![Tableau de bord](docs/dashboard.png)

## Fonctionnalités

- Revenus et dépenses par catégorie, montants stockés en **centimes** (pas d'erreurs d'arrondi float).
- **Budgets mensuels** par catégorie avec alertes : `ok`, `warning` (≥ 80 %), `over` (dépassé).
- Bilan mensuel : revenus, dépenses, solde, taux d'épargne, répartition par catégorie, historique 6 mois.
- **Import / export CSV** (import atomique : tout ou rien, erreur indiquée avec le numéro de ligne).
- Tableau de bord web (graphiques SVG sans bibliothèque externe, thème clair/sombre automatique).
- Données de démonstration fictives (`budget seed`).

## Démarrage rapide

```bash
git clone https://github.com/VOTRE-UTILISATEUR/budget-manager-mad.git
cd budget-manager-mad
pip install -e .            # ou : python -m budgetma ...

budget init                 # crée budget.db + catégories par défaut
budget seed                 # (facultatif) données de démo
budget serve                # http://127.0.0.1:8000
```

### Avec Docker

```bash
docker compose up --build   # http://localhost:8000 — données persistées dans un volume
```

## Commandes CLI

| Commande | Exemple |
|---|---|
| Revenu | `budget income 8500 Salaire -d 2026-12-01 -n "Salaire"` |
| Dépense | `budget expense 49,90 Alimentation -n "Marché"` |
| Lister | `budget list -m 2026-12 -c Loyer -l 20` |
| Supprimer | `budget delete 12` |
| Catégorie | `budget category add Sport expense` · `budget category list` |
| Budget | `budget budget set Alimentation 3000 -m 2026-12` · `budget budget status` |
| Bilan | `budget summary -m 2026-12` |
| Export / import | `budget export -o compta.csv` · `budget import compta.csv` |
| Web | `budget serve --host 127.0.0.1 --port 8000` |

Le fichier de base se choisit avec `--db chemin.db` ou la variable d'environnement `BUDGET_DB`.
Format CSV : `date,type,category,amount,note` (`type` = `income` ou `expense`).

## API JSON

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/api/dashboard?month=AAAA-MM` | Tout le tableau de bord |
| GET | `/api/transactions?month=AAAA-MM` | Transactions |
| POST | `/api/transactions` | `{"type","category","amount","date","note"}` |
| DELETE | `/api/transactions/<id>` | Supprime |
| GET | `/health` | Sonde de santé (Docker) |

## Architecture

```
budgetma/
  money.py     montants (parse / format MAD, centimes)
  db.py        connexion SQLite + schéma (contraintes CHECK, clés étrangères, index)
  ledger.py    logique métier : catégories, transactions, budgets, rapports, CSV
  cli.py       interface argparse
  web.py       serveur HTTP + API JSON (http.server)
  static/      tableau de bord (HTML / CSS / JS)
tests/         45 tests (pytest) : métier, CLI, API web
```

Choix techniques :

- **SQLite** avec contraintes d'intégrité (`CHECK`, `FOREIGN KEY`, `UNIQUE`) et requêtes **paramétrées** (pas d'injection SQL).
- Le front construit le DOM via `textContent` (pas d'injection XSS) ; le serveur envoie une **Content-Security-Policy** `default-src 'self'` et seuls trois fichiers statiques sont servis (liste blanche, pas de traversée de répertoires).
- Le conteneur Docker tourne en **utilisateur non-root**, avec `HEALTHCHECK`, et le port n'est exposé que sur `127.0.0.1` dans `docker-compose.yml`.

> ⚠️ Le tableau de bord n'a **pas d'authentification** : il est prévu pour un usage local. Ne l'exposez pas sur Internet sans reverse proxy authentifié.

## Développement

```bash
pip install -e ".[dev]"
make lint      # ruff
make test      # pytest + couverture (≈ 92 %)
```

La CI (`.github/workflows/ci.yml`) lance lint + tests sur Python 3.10 → 3.13, puis construit l'image Docker et vérifie `/health`.

## Idées d'évolution

Transactions récurrentes, multi-comptes, authentification du tableau de bord, export PDF, gestion de plusieurs devises.

## Licence

MIT — voir [LICENSE](LICENSE).
