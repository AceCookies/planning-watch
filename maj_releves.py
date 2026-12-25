#!/usr/bin/env python3
"""
maj_releves.py — Récupère et lit les relevés d'activité mensuels.

Le relevé est le document officiel de tes heures : c'est lui qui sert à
contrôler les bulletins de paie. Il est relu tout seul par planning_watch.py ;
tu peux aussi le lancer à la main :

    ./venv/bin/python maj_releves.py             cherche les nouveaux relevés
    ./venv/bin/python maj_releves.py --complet   reprend tout depuis le début
    ./venv/bin/python maj_releves.py --local     relit seulement les PDF déjà là

Les PDF vont dans releves/, les heures dans releves.json (sans ton nom).
"""

import logging
import re
import sys
from datetime import date

import stockage

logging.getLogger("pdfminer").setLevel(logging.ERROR)
log = logging.getLogger("planning_watch.releves")

FICHIER = "releves.json"
DOSSIER = "releves"
ID_MIN, ID_MAX, TROU_MAX = 150, 400, 14   # plage d'identifiants testée sur le site
SOLDE_LE = 20                   # jour du mois suivant à partir duquel un relevé est à jour

D = r"\d{2}/\d{2}/\d{4}"
COLONNES = ["Date", "Prev", "HPRE", "Vac", "HW", "Nuit", "Dimanche", "Férié", "ABS", "Panier", "IK", "HAB"]


def _iso(s: str) -> str:
    return f"{s[6:]}-{s[3:5]}-{s[:2]}"


def _nb(s: str) -> float:
    try:
        return float(s.replace(",", "."))
    except (ValueError, AttributeError):
        return 0.0


def _plages(s: str) -> list:
    return [[a, b] for a, b in re.findall(r"(\d{2}:\d{2})\s+(\d{2}:\d{2})", s or "")]


def lire_releve(source) -> dict:
    """Lit un relevé PDF. Renvoie {} si ce n'en est pas un."""
    import pdfplumber
    jours, cycles, total = {}, {}, None
    mois = edition = None
    courant = None
    with pdfplumber.open(source) as doc:
        for page in doc.pages:
            texte = page.extract_text() or ""
            if mois is None:
                m = re.search(rf"({D})\s+AU\s+({D})", texte)
                if not m:
                    return {}
                mois = _iso(m[1])[:7]
            m = re.search(rf"Edition du\s*:\s*({D})(?:\s+(\d{{2}}:\d{{2}}))?", texte)
            if m:
                edition = _iso(m[1]) + ("T" + m[2] if m[2] else "")
            for tableau in page.extract_tables():
                for ligne in tableau:
                    c = [(x or "").strip() for x in ligne]
                    if len(c) != len(COLONNES) or not any(c) or c[0] == "Date" or " AU " in c[0]:
                        continue
                    periode = re.search(rf"({D}) au ({D})", c[0])
                    if periode:
                        courant = None
                        a, b = _iso(periode[1]), _iso(periode[2])
                        t = {"debut": a, "fin": b, "prevu": _nb(c[2]), "h": _nb(c[4]), "nuit": _nb(c[5]),
                             "dimanche": _nb(c[6]), "ferie": _nb(c[7]), "abs": _nb(c[8]),
                             "paniers": int(_nb(c[9])), "transport": _nb(c[10])}
                        nb = (date.fromisoformat(b) - date.fromisoformat(a)).days + 1
                        if a.endswith("-01") and a[:7] == b[:7] == mois and nb >= 28 and t["transport"]:
                            total = t
                        elif nb in (28, 42) and date.fromisoformat(a).weekday() == 0:
                            cycles[b] = t
                    elif re.match(D, c[0]):     # en bas de page, la case date peut contenir toute la ligne
                        courant = _iso(c[0][:10])
                        fait = _plages(c[3])
                        jours[courant] = {"prevu": _plages(c[1]), "fait": fait, "h": _nb(c[4]), "hp": 0.0,
                                          "nuit": _nb(c[5]), "dimanche": _nb(c[6]), "ferie": _nb(c[7]),
                                          "abs": _nb(c[8]), "panier": 1 if fait else 0, "codes": []}
                        _codes(jours[courant], c[1] + " " + c[3])
                    elif c[0] == "" and courant:
                        j = jours[courant]
                        j["fait"] += _plages(c[3])
                        _codes(j, c[3])
                        # la dernière ligne chiffrée du bloc porte ce qui est réellement compté
                        if c[2] or c[8] or c[9] or c[11]:
                            j.update(hp=_nb(c[2]), h=_nb(c[4]), nuit=_nb(c[5]), dimanche=_nb(c[6]),
                                     ferie=_nb(c[7]), abs=_nb(c[8]), panier=int(_nb(c[9])))
                    elif courant and re.match(r"\d", c[0]) and not any(c[1:]):
                        # bloc coupé par un saut de page : ses totaux arrivent collés dans une case.
                        # On garde les chiffres de la première ligne, sauf si c'est une absence.
                        j = jours[courant]
                        _codes(j, c[0])
                        if {"CP", "ML", "ABS"} & set(j["codes"]):
                            j.update(h=0.0, nuit=0.0, dimanche=0.0, ferie=0.0, panier=0, abs=_nb(c[0].split()[-1]))
                    else:
                        courant = None
    if not jours:
        return {}
    return {"mois": mois, "edition": edition, "jours": jours, "cycles": cycles, "total": total}


def _codes(jour: dict, texte: str) -> None:
    for mot in re.sub(r"\d{2}:\d{2}", " ", texte).split():
        if mot not in ("OFF", "OUVRABL") and not re.fullmatch(r"[\d.]+", mot) and mot not in jour["codes"]:
            jour["codes"].append(mot)


def definitif(mois: str, edition: str) -> bool:
    """
    Le relevé d'un mois se remplit avec une ou deux semaines de retard sur le planning :
    imprimé trop tôt, il montre encore les anciens horaires. Il ne fait foi qu'une fois
    le mois soldé, vers le 20 du mois suivant.
    """
    a, m = int(mois[:4]), int(mois[5:])
    a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return (edition or "") >= f"{a}-{m:02d}-{SOLDE_LE:02d}"


def charger() -> dict:
    d = stockage.lire_json(FICHIER, {}) or {}
    return d if isinstance(d, dict) else {}


def importer(tout: bool = False) -> int:
    """Lit les PDF de releves/ nouveaux ou modifiés. Renvoie le nombre de mois lus."""
    dossier = stockage.chemin(DOSSIER)
    if not dossier.is_dir():
        return 0
    d = {} if tout else charger()
    base = {k: dict(d.get(k) or {}) for k in ("mois", "jours", "cycles", "lus")}
    lus = 0
    for f in sorted(dossier.glob("*.pdf")):
        marque = f"{f.stat().st_size}-{int(f.stat().st_mtime)}"
        if base["lus"].get(f.name) == marque:
            continue
        base["lus"][f.name] = marque
        try:
            r = lire_releve(f)
        except Exception as e:
            log.warning("Relevé %s illisible : %s", f.name, e)
            continue
        if not r:
            continue
        lus += 1
        base["mois"][r["mois"]] = {"edition": r["edition"], "total": r["total"], "fichier": f.name}
        for j, v in r["jours"].items():
            # un relevé déborde sur le mois voisin : le relevé du mois lui-même fait foi
            if j[:7] == r["mois"] or j not in base["jours"]:
                base["jours"][j] = v
        base["cycles"].update(r["cycles"])
    if lus:                                     # rien de lu = on ne touche à rien
        stockage.ecrire_json(FICHIER, {k: dict(sorted(v.items())) for k, v in base.items()})
    return lus


def telecharger(session, base_url: str, complet: bool = False) -> int:
    """Télécharge les relevés manquants, et rafraîchit ceux qui ne sont pas encore définitifs."""
    dossier = stockage.chemin(DOSSIER)
    dossier.mkdir(exist_ok=True)
    connus = sorted(int(m[1]) for m in (re.match(r"releve_(\d+)\.pdf$", f.name) for f in dossier.glob("*.pdf")) if m)
    fin = 0
    if connus and not complet:
        fin = connus[-1]
        recents = sorted((charger().get("mois") or {}).items())[-4:]
        provisoires = {int(n[1]) for m, i in recents if not definitif(m, i.get("edition"))
                       for n in [re.match(r"releve_(\d+)\.pdf$", i.get("fichier") or "")] if n}
        a_voir = sorted(provisoires | set(connus[-2:])) + list(range(fin + 1, fin + 1 + TROU_MAX))
    else:
        a_voir = range(ID_MIN, ID_MAX + 1)
    nb, dernier, erreurs = 0, None, 0
    for i in a_voir:
        if dernier is not None and i - max(dernier, fin) > TROU_MAX:
            break
        try:
            r = session.get(f"{base_url}/personnel/v2/visuRelevev3.php?id={i}", timeout=20)
        except Exception as e:
            erreurs += 1
            if erreurs >= 5:
                raise RuntimeError(f"Le site ne répond pas sur les relevés ({e}).") from e
            continue
        debut = r.content.find(b"%PDF")
        if r.status_code != 200 or debut < 0 or len(r.content) - debut < 5000:
            continue
        cible = dossier / f"releve_{i}.pdf"
        contenu = r.content[debut:]
        dernier = i
        nb += 1
        if not cible.exists() or cible.read_bytes() != contenu:
            stockage.ecrire_octets(cible, contenu)
    return nb


def mettre_a_jour(session, base_url: str, complet: bool = False) -> tuple:
    """Téléchargement puis lecture. Renvoie (PDF trouvés, mois lus)."""
    return telecharger(session, base_url, complet), importer()


def main() -> int:
    if "--local" in sys.argv:
        print(f"{importer(tout=True)} relevé(s) lu(s).")
        return 0
    import requests
    import planning_watch as pw
    s = requests.Session()
    s.headers.update(pw.HEADERS)
    pw.detecter_url_active(s)
    pw.login(s)
    trouves, lus = mettre_a_jour(s, pw.BASE_URL, "--complet" in sys.argv)
    mois = sorted(charger().get("mois", {}))
    if not trouves:
        print("Aucun relevé trouvé sur le site. Les anciens sont conservés.")
        return 1
    print(f"{trouves} relevé(s) sur le site, {lus} nouveau(x) ou modifié(s).")
    print(f"Mois disponibles : {mois[0]} à {mois[-1]}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
