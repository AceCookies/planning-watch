#!/usr/bin/env python3
"""
versions.py — Compare la version installée à celle de GitHub.

La mise à jour elle-même est faite par update.sh : elle sauvegarde les
données, vérifie que la nouvelle version démarre, et revient en arrière sinon.
"""

import os
import subprocess
from datetime import datetime, timedelta

import stockage

CACHE = "version_info.json"
JOURNAL = "maj.log"


def locale() -> str:
    try:
        return (stockage.RACINE / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "?"


def _git(*args, delai: int = 40) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    r = subprocess.run(["git", "-C", str(stockage.RACINE), *args], capture_output=True, text=True,
                       timeout=delai, env=env)
    if r.returncode:
        raise RuntimeError((r.stderr or "git a échoué").strip().splitlines()[-1][:200])
    return r.stdout.strip()


def cache() -> dict:
    d = stockage.lire_json(CACHE, {}) or {}
    d["locale"] = locale()
    if d.get("distante") == d["locale"] and d.get("commit") and d["commit"] == d.get("commit_distant"):
        d["disponible"] = False
    return d


def verifier(force: bool = False) -> dict:
    """Interroge GitHub, au plus toutes les 6 heures."""
    d = cache()
    try:
        recent = datetime.now() - datetime.fromisoformat(d.get("vu", "")) < timedelta(hours=6)
    except ValueError:
        recent = False
    if recent and not force:
        return d
    d = {"vu": datetime.now().isoformat(timespec="minutes"), "locale": locale(), "disponible": False,
         "distante": None, "nouveautes": [], "erreur": None}
    try:
        if not (stockage.RACINE / ".git").exists():
            raise RuntimeError("Cette installation ne vient pas de GitHub, elle ne peut pas se mettre à jour seule.")
        _git("fetch", "--quiet", "origin", "main")
        d["commit"], d["commit_distant"] = _git("rev-parse", "HEAD"), _git("rev-parse", "origin/main")
        retard = int(_git("rev-list", "--count", "HEAD..origin/main"))
        d["disponible"] = retard > 0
        d["distante"] = _git("show", "origin/main:VERSION") if retard else d["locale"]
        if retard:
            d["nouveautes"] = [l for l in _git("log", "--no-merges", "--format=%s", "-n", "8",
                                               "HEAD..origin/main").splitlines() if l]
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as e:
        d["erreur"] = str(e)[:200]
    try:
        stockage.ecrire_json(CACHE, d)
    except OSError:
        pass
    return d


def installer() -> None:
    """Lance update.sh en arrière-plan ; le dashboard redémarre à la fin."""
    with open(stockage.chemin(JOURNAL), "w", encoding="utf-8") as f:
        subprocess.Popen(["bash", str(stockage.RACINE / "update.sh")], cwd=str(stockage.RACINE),
                         stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
