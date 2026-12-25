#!/usr/bin/env python3
"""Prévisionnel de salaire du mois en cours, calculé depuis planning_state.json.
S'affine au fil du mois à mesure que les horaires tombent.
Barèmes CCN Prévention/Sécurité annexe VIII (IDCC 1351)."""
import json
import re
from datetime import date, datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PLANNING_STATE = SCRIPT_DIR / "planning_state.json"

# --- Barèmes (modifiables ici si taux revalorisés) ---
TAUX_HORAIRE = 14.19
MAJ_NUIT = TAUX_HORAIRE * 0.25        # +25 % (plage 21h-6h)
MAJ_DIMANCHE = TAUX_HORAIRE * 0.50    # +50 %
PANIER = 6.87                         # 1 par jour travaillé
PRIME_HABILLAGE = 2.16                # par jour travaillé
HEURES_CONTRAT = 151.67               # mensualisation temps plein
TAUX_NET = 0.828                      # ratio net/brut calibré sur 20 bulletins réels (80-87%)

MAJ_FERIE = TAUX_HORAIRE * 1.00       # +100 % (jour férié travaillé)

TIME_RE = re.compile(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def _paques(annee: int) -> date:
    """Dimanche de Pâques (algorithme de Butcher)."""
    a = annee % 19
    b = annee // 100
    c = annee % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = ((h + l - 7 * m + 114) % 31) + 1
    return date(annee, mois, jour)


def jours_feries(annee: int) -> set:
    """Ensemble des jours fériés légaux français (métropole) pour une année."""
    from datetime import timedelta
    paques = _paques(annee)
    return {
        date(annee, 1, 1),            # Jour de l'an
        paques + timedelta(days=1),   # Lundi de Pâques
        date(annee, 5, 1),            # Fête du travail
        date(annee, 5, 8),            # Victoire 1945
        paques + timedelta(days=39),  # Ascension
        paques + timedelta(days=50),  # Lundi de Pentecôte
        date(annee, 7, 14),           # Fête nationale
        date(annee, 8, 15),           # Assomption
        date(annee, 11, 1),           # Toussaint
        date(annee, 11, 11),          # Armistice
        date(annee, 12, 25),          # Noël
    }


def _mins(h, m):
    return int(h) * 60 + int(m)


def _heures_creneau(d1, m1, d2, m2):
    deb = _mins(d1, m1); fin = _mins(d2, m2)
    if fin <= deb:
        fin += 1440
    return deb, fin


def analyser_jour(valeur: str):
    """Retourne dict {travaille, heures, nuit, duree, code} pour une valeur de planning."""
    v = (valeur or "").strip()
    vup = v.upper()
    # Non travaillés
    if not v or vup.startswith("OFF") or "NON DISPONIBLE" in vup:
        return {"travaille": False, "code": "OFF"}
    if vup.startswith("ML"):
        return {"travaille": False, "code": "ML"}
    if vup.startswith("CP"):
        return {"travaille": False, "code": "CP"}
    if vup.startswith("ABS") or vup.startswith("PER"):
        return {"travaille": False, "code": "ABS"}

    # Un ou plusieurs créneaux horaires (formation = plusieurs blocs)
    creneaux = TIME_RE.findall(v)
    if not creneaux:
        return {"travaille": False, "code": "?"}

    duree = 0.0
    nuit = 0.0
    for d1, m1, d2, m2 in creneaux:
        deb, fin = _heures_creneau(d1, m1, d2, m2)
        duree += (fin - deb) / 60
        nuit += sum(1 for mn in range(deb, fin) if (mn // 60) % 24 >= 21 or (mn // 60) % 24 < 6) / 60

    code = "travail"
    if "FOR" in vup:
        code = "formation"
    return {"travaille": True, "duree": round(duree, 2), "nuit": round(nuit, 2), "code": code}


def previsionnel_mois(state: dict, annee: int, mois: int) -> dict:
    """Calcule le prévisionnel pour un mois donné à partir du planning."""
    jours_trav = 0
    jours_formation = 0
    h_travail = 0.0
    h_formation = 0.0
    h_nuit = 0.0
    h_dimanche = 0.0
    h_ferie = 0.0         # heures travaillées un jour férié (majoration +100%)
    jours_feries_trav = 0
    paniers = 0
    jours_connus = 0      # jours du mois présents dans le planning
    jours_restants = 0    # jours du mois pas encore dans le planning
    jours_cp = 0          # congés payés (fausse le calcul : paiement CP à part)
    jours_maladie = 0     # ML (maintien de salaire à part)
    jours_absence = 0     # ABS/PER
    detail = []

    import calendar
    nb_jours = calendar.monthrange(annee, mois)[1]
    aujourdhui = date.today()
    feries = jours_feries(annee)

    for dd in range(1, nb_jours + 1):
        d = date(annee, mois, dd)
        ds = d.strftime("%d/%m/%Y")
        valeur = state.get(ds)
        if valeur is None:
            jours_restants += 1
            continue
        jours_connus += 1
        info = analyser_jour(valeur)
        if not info["travaille"]:
            if info["code"] == "CP":
                jours_cp += 1
            elif info["code"] == "ML":
                jours_maladie += 1
            elif info["code"] == "ABS":
                jours_absence += 1
            detail.append((ds, info["code"], 0.0))
            continue
        paniers += 1
        if info["code"] == "formation":
            jours_formation += 1
            h_formation += info["duree"]
        else:
            jours_trav += 1
            h_travail += info["duree"]
        h_nuit += info["nuit"]
        if d.weekday() == 6:   # dimanche
            h_dimanche += info["duree"]
        if d in feries:        # jour férié travaillé → majoration +100%
            h_ferie += info["duree"]
            jours_feries_trav += 1
        detail.append((ds, info["code"], info["duree"]))

    h_total = h_travail + h_formation

    # --- Calcul salaire ---
    # Le salaire de base est mensualisé (151,67h), il ne bouge pas avec les CP :
    # un jour de congé payé est indemnisé au même niveau qu'un jour travaillé,
    # donc le base reste identique. Les CP "remplacent" juste des jours travaillés
    # (d'où moins de paniers/nuit/dim ces jours-là), sans baisser le salaire de base.
    base = HEURES_CONTRAT * TAUX_HORAIRE
    mn = h_nuit * MAJ_NUIT
    md = h_dimanche * MAJ_DIMANCHE
    mf = h_ferie * MAJ_FERIE          # majoration férié +100%
    pan = paniers * PANIER
    hab = paniers * PRIME_HABILLAGE

    # Retenue maladie : chaque jour ML retire ~1 journée de salaire de base
    # (le bulletin l'applique via "RETENUE ABSENCE MALADIE"). Les IJSS/maintien
    # employeur compensent en partie, mais sur la fiche de paie brute la retenue
    # apparaît. ~1 jour = base mensuel / 30 jours ouvrés moyens.
    RETENUE_ML_JOUR = round(HEURES_CONTRAT * TAUX_HORAIRE / 30, 2)  # ≈ 71,7€/jour... ajusté ci-dessous
    # Calibré sur bulletin réel : 2 jours ML = -223,60€ => ~111,80€/jour
    RETENUE_ML_JOUR = 111.80
    retenue_ml = jours_maladie * RETENUE_ML_JOUR

    brut = base + mn + md + mf + pan + hab - retenue_ml
    net = brut * TAUX_NET

    return {
        "mois": f"{annee}-{mois:02d}",
        "jours_travailles": jours_trav,
        "jours_formation": jours_formation,
        "jours_connus": jours_connus,
        "jours_restants": jours_restants,
        "h_travail": round(h_travail, 1),
        "h_formation": round(h_formation, 1),
        "h_total": round(h_total, 1),
        "h_nuit": round(h_nuit, 1),
        "h_dimanche": round(h_dimanche, 1),
        "h_ferie": round(h_ferie, 1),
        "jours_feries_trav": jours_feries_trav,
        "paniers": paniers,
        "lignes": {
            "base": round(base, 2),
            "maj_nuit": round(mn, 2),
            "maj_dimanche": round(md, 2),
            "maj_ferie": round(mf, 2) if h_ferie else 0,
            "paniers": round(pan, 2),
            "habillage": round(hab, 2),
            "retenue_ml": round(-retenue_ml, 2) if jours_maladie else 0,
        },
        "brut": round(brut, 2),
        "net_estime": round(net, 2),
        "complet": jours_restants == 0,
        "jours_cp": jours_cp,
        "jours_maladie": jours_maladie,
        "jours_absence": jours_absence,
        # Fiabilité :
        #  - "bonne"   : mois standard, estimation fiable
        #  - "moyenne" : CP (base maintenu, mais indemnité précise à confirmer) ou maladie (retenue estimée)
        #  - "reduite" : absences non payées ou cas complexes
        "fiabilite": "reduite" if jours_absence else ("moyenne" if (jours_cp or jours_maladie) else "bonne"),
    }


def previsionnel_courant(state: dict = None) -> dict:
    """Prévisionnel du mois en cours."""
    if state is None:
        state = json.loads(PLANNING_STATE.read_text(encoding="utf-8"))
    t = date.today()
    return previsionnel_mois(state, t.year, t.month)


if __name__ == "__main__":
    import sys
    state = json.loads(PLANNING_STATE.read_text(encoding="utf-8"))
    if len(sys.argv) == 3:
        p = previsionnel_mois(state, int(sys.argv[1]), int(sys.argv[2]))
    else:
        p = previsionnel_courant(state)
    print(json.dumps(p, ensure_ascii=False, indent=2))
