#!/usr/bin/env python3
"""
stockage.py — Lecture et écriture des fichiers de données.

Toutes les écritures sont atomiques : on écrit à côté, puis on remplace.
Si le disque est plein ou si le programme est coupé en plein milieu, l'ancien
fichier reste intact (c'est ce qui avait vidé planning_state.json une fois).
"""

import json
import os
import re
import tempfile
from pathlib import Path

RACINE = Path(__file__).resolve().parent
# PW_DONNEES permet de faire tourner la démo et les tests sur un dossier à part.
DONNEES = Path(os.getenv("PW_DONNEES") or RACINE)


def chemin(nom: str) -> Path:
    return DONNEES / nom


def ecrire_octets(dest: Path, contenu: bytes, prive: bool = True) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenu)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600 if prive else 0o644)
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def ecrire_texte(dest: Path, texte: str, prive: bool = True) -> None:
    ecrire_octets(dest, texte.encode("utf-8"), prive)


def lire_json(nom: str, defaut=None):
    """Lit un fichier JSON. Renvoie `defaut` s'il est absent, vide ou abîmé."""
    try:
        return json.loads(chemin(nom).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return defaut


def ecrire_json(nom: str, objet) -> None:
    ecrire_texte(chemin(nom), json.dumps(objet, ensure_ascii=False, indent=1))


def masquer_webhooks(texte: str) -> str:
    """Un webhook Discord est un secret : quiconque l'a peut écrire dans ton salon."""
    return re.sub(r"(?:https?://[^\s/]+)?/api/(?:v\d+/)?webhooks/[^\s'\")]+", "[webhook]", texte)
