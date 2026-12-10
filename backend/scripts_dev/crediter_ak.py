"""Crédit manuel d'AK pour le développement et les tests locaux.

Les AK se gagnent normalement uniquement par la série de connexions
quotidiennes. Ce script ne change pas cette règle : il sert seulement à
alimenter un compte de test pour recetter la génération payée en AK, sans
attendre plusieurs jours.

Sécurité :

* refusé si ``ENV`` n'est pas explicitement un environnement de dev/test
  (``is_prod()`` considère toute valeur absente ou inconnue comme la
  production) ;
* crédit tracé dans ``ak_mouvements`` avec le motif ``ajustement_admin`` et
  l'origine du script, donc l'invariant ``solde_ak == SUM(montant)`` reste
  vérifiable ;
* aucune route HTTP, aucun accès public.

Usage :

    cd backend
    python -m scripts_dev.crediter_ak --email eleve@test.cm --montant 50
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

# Même chargement que ``app/main.py`` : chemin absolu vers ``backend/.env``,
# indépendant du répertoire de travail courant.
_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=_ENV_FILE)

from app.core import ak as ak_module  # noqa: E402
from app.core.config import is_prod  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.db_models import UserORM  # noqa: E402


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crédite des AK sur un compte (développement uniquement).",
    )
    parser.add_argument("--email", required=True, help="E-mail du compte à créditer.")
    parser.add_argument(
        "--montant",
        required=True,
        type=int,
        help="Nombre d'AK à ajouter (entier strictement positif).",
    )
    args = parser.parse_args(argv)
    if args.montant <= 0:
        parser.error("--montant doit être strictement positif")
    return args


def main(argv: list[str] | None = None) -> int:
    if is_prod():
        print(
            "Refusé : ce script est réservé au développement. "
            "Définis ENV=dev (ou dev/test) pour l'autoriser.",
            file=sys.stderr,
        )
        return 2

    args = _parse_args(argv)
    email = args.email.strip().lower()

    with SessionLocal() as db:
        user = db.query(UserORM).filter(UserORM.email == email).one_or_none()
        if user is None:
            print(f"Aucun compte pour l'e-mail {args.email!r}.", file=sys.stderr)
            return 1

        avant = int(user.solde_ak or 0)
        ak_module.crediter_ak(
            db,
            user,
            args.montant,
            "ajustement_admin",
            details={"source": "scripts_dev/crediter_ak.py"},
        )
        print(
            f"{args.montant} AK crédités à {email} : "
            f"{avant} -> {int(user.solde_ak or 0)} AK."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
