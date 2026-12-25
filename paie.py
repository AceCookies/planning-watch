#!/usr/bin/env python3
"""
paie.py — Le moteur : heures, majorations, brut, cotisations, net.

Règles retrouvées ligne par ligne sur 22 vrais bulletins (CCN prévention-
sécurité, annexe VIII « sûreté aérienne et aéroportuaire », IDCC 1351) :

  - le bulletin du mois M paie le salaire de base du mois M, plus les
    variables (nuit, dimanche, fériés, paniers…) du mois M-1 ;
  - heures sup : ce qui dépasse 140 h travaillées sur un cycle de 4 semaines,
    payé sur le bulletin qui suit le mois où le cycle finit ;
  - heures cyclées : ce qui dépasse 140 h grâce aux absences comptées
    (congés, maladie), payé au taux normal ;
  - absence : heures × salaire de base / (jours ouvrés du mois × 7) ;
  - prime de décalage : une par code DEC_48h, V+ ou RET_VOL. Pas pour PM ;
  - paniers et transport s'ajoutent après les cotisations.
"""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

MOIS_FR = ["", "janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre"]

# Cotisations salariales, en % (non-cadre, sous le plafond de la sécu)
VIEILLESSE_PLAF, VIEILLESSE_DEPLAF, RETRAITE_COMP = 6.90, 0.40, 4.01
CSG_DEDUCTIBLE, CSG_NON_DEDUCTIBLE, ASSIETTE_CSG = 6.80, 2.90, 98.25
EXO_HEURES_SUP = 11.31

HEURES_CP = 35 / 6                 # un jour de congé ouvrable compte 5,833 h dans le cycle
HEURES_JOUR_DEFAUT = 7.75          # vacation moyenne, si l'horaire d'un jour d'absence est inconnu
CODES_DECALAGE = ("DEC_48H", "V+", "RET_VOL")
MOIS_PPI = (1, 4, 7, 10)

PLAGE = re.compile(r"(\d{1,2})\s*[:hH]\s*(\d{2})\s*-\s*(\d{1,2})\s*[:hH]\s*(\d{2})")
GENRES_TRAVAIL = ("travail", "formation")


def arrondi(x: float) -> float:
    """Arrondi au centime comme sur un bulletin (0,5 vers le haut)."""
    return float(Decimal(repr(round(x, 7))).quantize(Decimal("0.01"), ROUND_HALF_UP))


def mois_avant(a: int, m: int) -> tuple:
    return (a, m - 1) if m > 1 else (a - 1, 12)


def mois_apres(a: int, m: int) -> tuple:
    return (a, m + 1) if m < 12 else (a + 1, 1)


def cle_mois(a: int, m: int) -> str:
    return f"{a}-{m:02d}"


def nom_mois(cle: str) -> str:
    return f"{MOIS_FR[int(cle[5:7])]} {cle[:4]}"


# ---------------------------------------------------------------------------
# Jours fériés
# ---------------------------------------------------------------------------

def _paques(annee: int) -> date:
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return date(annee, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


@lru_cache(maxsize=None)
def feries(annee: int) -> dict:
    p = _paques(annee)
    return {
        date(annee, 1, 1): "Jour de l'an", p + timedelta(1): "Lundi de Pâques",
        date(annee, 5, 1): "Fête du travail", date(annee, 5, 8): "8 mai 1945",
        p + timedelta(39): "Ascension", p + timedelta(50): "Lundi de Pentecôte",
        date(annee, 7, 14): "Fête nationale", date(annee, 8, 15): "Assomption",
        date(annee, 11, 1): "Toussaint", date(annee, 11, 11): "Armistice", date(annee, 12, 25): "Noël",
    }


def ferie(d: date):
    return feries(d.year).get(d)


def jours_ouvres(a: int, m: int) -> int:
    """Du lundi au vendredi, fériés compris : c'est la base utilisée par le bulletin."""
    return sum(1 for j in range(1, calendar.monthrange(a, m)[1] + 1) if date(a, m, j).weekday() < 5)


# ---------------------------------------------------------------------------
# Une journée
# ---------------------------------------------------------------------------

@dataclass
class Jour:
    d: date
    genre: str                      # travail formation repos cp maladie absence inconnu autre
    texte: str = ""                 # valeur telle qu'affichée sur le site
    plages: list = field(default_factory=list)      # [(début, fin)] en minutes, fin > 1440 si après minuit
    codes: list = field(default_factory=list)
    heures: float = 0.0
    nuit: float = 0.0
    dimanche: float = 0.0
    ferie: float = 0.0
    absence: float = 0.0            # heures d'absence comptées
    source: str = "planning"        # releve | planning | prevision
    prevu_on: bool = None           # le planning d'origine prévoyait-il de travailler ?
    definitif: bool = False         # relevé d'un mois soldé
    releve: str = ""                # ce que dit le relevé quand il n'est pas à jour

    @property
    def travaille(self) -> bool:
        return self.genre in GENRES_TRAVAIL

    @property
    def decalage(self) -> bool:
        return any(c.upper() in CODES_DECALAGE for c in self.codes)


def lire_texte(valeur: str) -> tuple:
    """« 14:00-15:30 FOR H+ 15:30-22:30 H+ » -> (genre, plages, codes)."""
    v = " ".join((valeur or "").split())
    haut = v.upper()
    if not v or "NON DISPONIBLE" in haut:
        return "inconnu", [], []
    plages = []
    for h1, m1, h2, m2 in PLAGE.findall(v):
        a, b = int(h1) * 60 + int(m1), int(h2) * 60 + int(m2)
        plages.append((a, b if b > a else b + 1440))
    codes = []
    for mot in re.split(r"[\s,;=>]+", PLAGE.sub(" ", v)):
        if mot and mot.upper() not in ("OFF", "OUVRABL", "OUVRABLE", "-") and mot not in codes:
            codes.append(mot)
    hauts = {c.upper() for c in codes}
    if "CP" in hauts:
        genre = "cp"
    elif "ML" in hauts:
        genre = "maladie"
    elif "ABS" in hauts:
        genre = "absence"
    elif "PER" in hauts or haut == "OFF" or haut.startswith("OFF "):
        genre = "repos"
    elif plages:
        genre = "formation" if "FOR" in hauts else "travail"
    else:
        genre = "autre"
    return genre, plages, codes


def _commun(a1, b1, a2, b2) -> int:
    return max(0, min(b1, b2) - max(a1, a2))


def compter(d: date, plages: list, nuit_debut: int = 21, nuit_fin: int = 6) -> tuple:
    """(heures, nuit, dimanche, férié). Après minuit, on compte dans le jour suivant."""
    total = nuit = dim = fer = 0
    for a, b in plages:
        total += b - a
        for k in (0, 1):
            j0 = k * 1440
            part = _commun(a, b, j0, j0 + 1440)
            if not part:
                continue
            jour = d + timedelta(k)
            if jour.weekday() == 6:
                dim += part
            if ferie(jour):
                fer += part
            nuit += _commun(a, b, j0, j0 + nuit_fin * 60) + _commun(a, b, j0 + nuit_debut * 60, j0 + 1440)
    return total / 60, nuit / 60, dim / 60, fer / 60


def jour_planning(d: date, valeur: str, regl: dict, prevu: str = None, source: str = "planning") -> Jour:
    """Journée lue sur le planning. `prevu` : horaire annoncé avant une absence."""
    genre, plages, codes = lire_texte(valeur)
    j = Jour(d, genre, valeur or "", plages, codes, source=source)
    if j.travaille:
        j.heures, j.nuit, j.dimanche, j.ferie = compter(d, plages, regl["NUIT_DEBUT"], regl["NUIT_FIN"])
        if any(c.upper() == "SOL" for c in codes):
            j.ferie = max(0.0, j.ferie - 7)
    elif genre == "cp":
        j.absence = HEURES_CP if d.weekday() != 6 and not ferie(d) else 0.0
    elif genre in ("maladie", "absence"):
        p = plages or lire_texte(prevu or "")[1]
        j.absence = compter(d, p)[0] if p else HEURES_JOUR_DEFAUT
    return j


def _min(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


def jour_releve(d: date, r: dict) -> Jour:
    """Journée lue sur le relevé officiel : on reprend ses chiffres, sans recalcul."""
    hauts = {c.upper() for c in r["codes"]}
    plages = []
    for a, b in r["fait"]:
        a, b = _min(a), _min(b)
        plages.append((a, b if b > a else b + 1440))
    if "CP" in hauts:
        genre = "cp"
    elif "ML" in hauts:
        genre = "maladie"
    elif r["h"] > 0:
        genre = "formation" if "FOR" in hauts else "travail"
    elif r["abs"] > 0 or "ABS" in hauts:
        genre = "absence"
    else:
        genre = "repos"
    texte = " / ".join(f"{a}-{b}" for a, b in r["fait"]) or ("OFF" if genre == "repos" else "")
    texte = " ".join([texte] + [c for c in r["codes"]]).strip()
    return Jour(d, genre, texte, plages, list(r["codes"]), r["h"], r["nuit"], r["dimanche"], r["ferie"],
                r["abs"], "releve")


# ---------------------------------------------------------------------------
# Variables d'un mois, heures sup d'un cycle
# ---------------------------------------------------------------------------

def variables(jours: dict, a: int, m: int, solidarite: bool = True) -> dict:
    """Additionne tout ce qui se paie en variable pour un mois travaillé."""
    v = {"mois": cle_mois(a, m), "heures": 0.0, "nuit": 0.0, "dimanche": 0.0, "ferie": 0.0, "paniers": 0,
         "cp": 0, "maladie": 0.0, "non_paye": 0.0, "jours_maladie": 0, "jours_absence": 0,
         "decalages": [], "feries": [], "solidarite": None,
         "total": calendar.monthrange(a, m)[1], "connus": 0, "prevus": 0, "releve": 0,
         "manquants": [], "a_verifier": []}
    solid = _jour_solidarite(jours, a) if solidarite else None
    for n in range(1, v["total"] + 1):
        d = date(a, m, n)
        j = jours.get(d)
        if j is None or j.genre == "inconnu":
            v["manquants"].append(d.isoformat())
            continue
        if j.source == "prevision":
            v["prevus"] += 1
        else:
            v["connus"] += 1
            v["releve"] += j.source == "releve" and j.definitif
        if j.travaille:
            v["heures"] += j.heures
            v["nuit"] += j.nuit
            v["dimanche"] += j.dimanche
            f = j.ferie
            if d == solid and j.source != "releve" and not any(c.upper() == "SOL" for c in j.codes):
                f = max(0.0, f - 7)
                v["solidarite"] = d.isoformat()
            v["ferie"] += f
            if f or j.ferie:
                v["feries"].append(d.isoformat())
            v["paniers"] += 1
            v["non_paye"] += j.absence          # retard ou départ anticipé non payé
        elif j.genre == "cp":
            v["cp"] += 1 if j.absence else 0
        elif j.genre == "maladie":
            v["maladie"] += j.absence
            v["jours_maladie"] += 1
        elif j.genre == "absence":
            v["non_paye"] += j.absence
            v["jours_absence"] += 1
        elif j.genre == "autre":
            v["a_verifier"].append({"d": d.isoformat(), "texte": j.texte})
        if j.decalage:
            v["decalages"].append(d.isoformat())
    for k in ("heures", "nuit", "dimanche", "ferie", "maladie", "non_paye"):
        v[k] = round(v[k], 3)
    return v


def _jour_solidarite(jours: dict, annee: int):
    """Premier férié travaillé de l'année (sauf si le site a déjà marqué un jour SOL)."""
    fer = sorted(d for d in feries(annee) if d in jours and jours[d].travaille and jours[d].source != "prevision")
    if any("SOL" in {c.upper() for c in jours[d].codes} for d in fer):
        return None
    # On ne peut l'affirmer que si les fériés précédents de l'année sont connus
    for d in sorted(feries(annee)):
        if d not in jours or jours[d].genre == "inconnu":
            return None
        if jours[d].travaille:
            return d if jours[d].source != "prevision" else None
    return None


def cycles_du_mois(jours: dict, a: int, m: int, debut_ref: date, semaines: int) -> list:
    """Cycles qui finissent dans le mois (a, m), avec leurs heures."""
    if not semaines:
        return []
    duree, seuil = semaines * 7, semaines * 35
    out = []
    premier, dernier = date(a, m, 1), date(a, m, calendar.monthrange(a, m)[1])
    k = (premier - debut_ref).days // duree - 1
    while True:
        deb = debut_ref + timedelta(k * duree)
        fin = deb + timedelta(duree - 1)
        k += 1
        if fin < premier:
            continue
        if fin > dernier:
            return out
        js = [jours.get(deb + timedelta(i)) for i in range(duree)]
        complet = all(j is not None and j.genre != "inconnu" and j.source != "prevision" for j in js)
        h = sum(j.heures for j in js if j and j.travaille)
        ab = sum(j.absence for j in js if j)
        sup = max(0.0, h - seuil) if complet else 0.0
        cyc = max(0.0, min(ab, h + ab - seuil)) if complet else 0.0
        out.append({"debut": deb.isoformat(), "fin": fin.isoformat(), "heures": round(h, 3),
                    "absences": round(ab, 3), "seuil": seuil, "complet": complet,
                    "sup": round(sup, 2), "cyclees": round(cyc, 2) if cyc >= 0.01 else 0.0})


# ---------------------------------------------------------------------------
# Du brut au net
# ---------------------------------------------------------------------------

def net_depuis_brut(brut: float, sup: float, paniers: float, transport: float, regl: dict,
                    divers: float = 0.0) -> dict:
    """Applique les cotisations. Juste à 2 centimes près sur les 22 bulletins de contrôle."""
    prev = arrondi(brut * regl["PREVOYANCE"] / 100)
    mut = regl["MUTUELLE"]
    vp, vd = arrondi(brut * VIEILLESSE_PLAF / 100), arrondi(brut * VIEILLESSE_DEPLAF / 100)
    rc = arrondi(brut * RETRAITE_COMP / 100)
    assiette = brut * ASSIETTE_CSG / 100 + prev + regl["MUTUELLE_PATRON"]
    csg_d, csg_n = arrondi(assiette * CSG_DEDUCTIBLE / 100), arrondi(assiette * CSG_NON_DEDUCTIBLE / 100)
    exo = arrondi(sup * EXO_HEURES_SUP / 100)
    cotis = prev + mut + vp + vd + rc + csg_d + csg_n
    avant = arrondi(brut - cotis + exo + paniers + transport + divers)
    sup_nette = sup * (1 - ASSIETTE_CSG / 100 * CSG_DEDUCTIBLE / 100)
    imposable = arrondi(brut - (cotis - csg_n) + regl["MUTUELLE_PATRON"] + exo - sup_nette)
    impot = arrondi(max(0.0, imposable) * regl["IMPOT"] / 100)
    return {
        "cotisations": [
            {"nom": "Retraite", "detail": "vieillesse et complémentaire", "e": -round(vp + vd + rc, 2)},
            {"nom": "CSG et CRDS", "detail": "", "e": -round(csg_d + csg_n, 2)},
            {"nom": "Mutuelle", "detail": "", "e": -mut},
            {"nom": "Prévoyance", "detail": "", "e": -prev},
        ] + ([{"nom": "Allègement sur les heures sup", "detail": "", "e": exo}] if exo else []),
        "total_cotisations": round(cotis - exo, 2), "imposable": imposable,
        "avant_impot": avant, "impot": impot, "net": arrondi(avant - impot),
    }


def _h(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _e(x: float) -> str:
    return f"{arrondi(x):.2f}".replace(".", ",")


def bulletin(v: dict, cycles: list, bv: dict, bp: dict, mois_paie: int, treizieme: bool = False,
             rappel: list = None) -> dict:
    """
    Construit un bulletin complet.
    v : variables du mois travaillé ; bv : barème de ce mois ; bp : barème du mois de paie.
    """
    a, m = int(v["mois"][:4]), int(v["mois"][5:])
    taux = bv["TAUX_HORAIRE"]
    base_v = arrondi(taux * bv["HEURES_MOIS"])
    base = arrondi(bp["TAUX_HORAIRE"] * bp["HEURES_MOIS"])
    heure_absence = base_v / (jours_ouvres(a, m) * 7)
    L = []

    def ligne(cle, nom, detail, montant, aide="", toujours=False):
        montant = arrondi(montant)
        if montant or toujours:
            L.append({"cle": cle, "nom": nom, "detail": detail, "e": montant, "aide": aide})

    ligne("base", "Salaire de base", f"{_h(bp['HEURES_MOIS'])} h × {_e(bp['TAUX_HORAIRE'])} €", base, toujours=True)
    for r in rappel or []:
        ligne("rappel", r["nom"], r["detail"], r["e"], "Différence entre l'ancien et le nouveau tarif sur les mois déjà payés.")
    ligne("nuit", "Majoration nuit", f"{_h(v['nuit'])} h × {_e(taux * bv['MAJ_NUIT'] / 100)} €",
          v["nuit"] * taux * bv["MAJ_NUIT"] / 100)
    ligne("dimanche", "Majoration dimanche", f"{_h(v['dimanche'])} h × {_e(taux * bv['MAJ_DIMANCHE'] / 100)} €",
          v["dimanche"] * taux * bv["MAJ_DIMANCHE"] / 100)
    ligne("ferie", "Majoration férié", f"{_h(v['ferie'])} h × {_e(taux * bv['MAJ_FERIE'] / 100)} €",
          v["ferie"] * taux * bv["MAJ_FERIE"] / 100,
          "Premier férié travaillé de l'année : 7 h partent en journée de solidarité, sans majoration."
          if v.get("solidarite") else "")
    sup, cyc = round(sum(c["sup"] for c in cycles), 2), round(sum(c["cyclees"] for c in cycles), 2)
    montant_sup = arrondi(sup * taux * 1.25)
    ligne("hs", "Heures sup à 125 %", f"{_h(sup)} h × {_e(taux * 1.25)} €", montant_sup,
          "Au-delà de 140 h travaillées sur un cycle de 4 semaines." if cycles and cycles[0]["seuil"] == 140 else "")
    ligne("hc", "Heures cyclées", f"{_h(cyc)} h × {_e(taux)} €", cyc * taux,
          "Au-delà du cycle grâce aux absences comptées (congés, maladie) : payées au taux normal.")
    ligne("decalage", "Prime de décalage", f"{len(v['decalages'])} × {_e(bv['PRIME_DECALAGE'])} €",
          len(v["decalages"]) * bv["PRIME_DECALAGE"], "Codes DEC_48h, V+ ou RET_VOL sur le planning.")
    if v["cp"]:
        jour_ret = arrondi(base_v / 26)
        paye = bv["CP_JOUR"] or jour_ret
        ligne("cp", "Congés payés", f"{v['cp']} j × ({_e(paye)} € − {_e(jour_ret)} €)",
              arrondi(v["cp"] * paye) - arrondi(v["cp"] * jour_ret),
              "Le bulletin retire les jours de congé du salaire de base puis les repaie, souvent un peu mieux.",
              toujours=True)
    ligne("ml", "Retenue maladie", f"{_h(v['maladie'])} h × {_e(heure_absence)} €", -v["maladie"] * heure_absence,
          "Hors indemnités de la sécu et complément éventuel de l'employeur.")
    ligne("anp", "Absence non payée", f"{_h(v['non_paye'])} h × {_e(heure_absence)} €",
          -v["non_paye"] * heure_absence, "Si l'absence est finalement payée, cette ligne saute.")
    ligne("habillage", "Prime d'habillage", f"{v['paniers']} × {_e(bv['HABILLAGE'])} €", v["paniers"] * bv["HABILLAGE"])
    if mois_paie in MOIS_PPI and bv["PPI"]:
        ligne("ppi", "Prime de performance", f"{_h(bv['PPI'])} % du salaire de base", base_v * bv["PPI"] / 100,
              "Attendue ce mois-ci d'après tes réglages. Le montant exact dépend de ton employeur.")
    if mois_paie == 11 and treizieme:
        ligne("pasa", "13e mois (PASA)", "un mois de salaire de base", base,
              "Prime annuelle de sûreté aéroportuaire, à partir d'un an d'ancienneté.")

    brut = round(sum(l["e"] for l in L), 2)
    paniers = arrondi(v["paniers"] * bv["PANIER"])
    transport = arrondi(v["paniers"] * bv["TRANSPORT"])
    net = net_depuis_brut(brut, montant_sup, paniers, transport, bp)
    return {"lignes": L, "brut": brut, "sup": sup, "cyclees": cyc, "cycles": cycles,
            "ajouts": [{"cle": "panier", "nom": "Paniers", "detail": f"{v['paniers']} × {_e(bv['PANIER'])} €", "e": paniers},
                       {"cle": "transport", "nom": "Transport", "detail": f"{v['paniers']} × {_e(bv['TRANSPORT'])} €",
                        "e": transport}],
            **net}


# ---------------------------------------------------------------------------
# Contrôle d'un bulletin reçu
# ---------------------------------------------------------------------------

def _somme(bulletins: dict, cle: str, de: str) -> tuple:
    """(quantité, montant, prix unitaire) payés pour un mois travaillé, tous bulletins confondus."""
    q = e = 0.0
    u = None
    for b in bulletins.values():
        for l in b["lignes"]:
            if l["cle"] == cle and l["de"] == de:
                q += l["q"] or 0.0
                e += l["e"]
                u = l["u"] or u
    return round(q, 3), round(e, 2), u


def controler(bulletins: dict, jours: dict, mois: str, regl_du_mois, debut_ref: date, semaines: int) -> dict:
    """
    Compare ce qui a été payé pour un mois travaillé (lignes « RAP AAAAMM »)
    avec les heures faites. On cherche dans TOUS les bulletins : une
    régularisation peut arriver plusieurs mois après.
    """
    a, m = int(mois[:4]), int(mois[5:])
    pm = cle_mois(*mois_apres(a, m))
    b = bulletins.get(pm)
    if not b:
        return {}
    regl = dict(regl_du_mois(mois))
    taux = (bulletins.get(mois) or b)["taux"] or regl["TAUX_HORAIRE"]
    v = variables(jours, a, m, solidarite=False)
    cyc = cycles_du_mois(jours, a, m, debut_ref, semaines)
    officiel = v["releve"] == v["total"]
    connu = not v["manquants"] and not v["prevus"]
    base_v = arrondi(taux * regl["HEURES_MOIS"])
    h_abs = base_v / (jours_ouvres(a, m) * 7)
    tol = 0.02 if officiel else 0.26
    cycles_ok = bool(cyc) and all(c["complet"] for c in cyc)
    prix = {"nuit": taux * regl["MAJ_NUIT"] / 100, "dimanche": taux * regl["MAJ_DIMANCHE"] / 100,
            "ferie": taux * regl["MAJ_FERIE"] / 100, "hs": taux * 1.25, "hc": taux, "ml": -h_abs, "anp": -h_abs}

    L = []

    def comparer(cle, nom, attendu, unite, verifiable=True, tolerance=tol):
        q, e, u = _somme(bulletins, cle, mois)
        if cle in ("decalage", "transport"):
            q = round(e / regl["PRIME_DECALAGE"], 2) if cle == "decalage" and regl["PRIME_DECALAGE"] else q
        pu = u or prix.get(cle) or {"panier": regl["PANIER"], "habillage": regl["HABILLAGE"],
                                    "decalage": regl["PRIME_DECALAGE"]}.get(cle, 0.0)
        if cle in ("ml", "anp"):
            pu = -h_abs
        if not q and not attendu:
            return
        ecart = round(q - attendu, 3)
        if not (verifiable and connu):
            etat = "inconnu"
        elif abs(ecart) <= tolerance:
            etat = "ok"
        else:
            etat = "plus" if ecart * (1 if pu >= 0 else -1) > 0 else "moins"
        L.append({"cle": cle, "nom": nom, "paye": round(q, 2), "attendu": round(attendu, 2), "unite": unite,
                  "ecart_e": arrondi(ecart * pu) if etat in ("plus", "moins") else 0.0, "etat": etat, "e": e})

    comparer("nuit", "Nuit", v["nuit"], "h")
    comparer("dimanche", "Dimanche", v["dimanche"], "h")
    comparer("ferie", "Férié", v["ferie"], "h")
    comparer("hs", "Heures sup", round(sum(c["sup"] for c in cyc), 2), "h", cycles_ok, max(tol, 0.02))
    comparer("hc", "Heures cyclées", round(sum(c["cyclees"] for c in cyc), 2), "h", cycles_ok, max(tol, 0.02))
    comparer("panier", "Paniers", v["paniers"], "", tolerance=0)
    comparer("habillage", "Habillage", v["paniers"], "", tolerance=0)
    comparer("decalage", "Prime de décalage", len(v["decalages"]), "", tolerance=0)
    comparer("ml", "Maladie", v["maladie"], "h")
    comparer("anp", "Absence non payée", v["non_paye"], "h")
    if v["cp"] or _somme(bulletins, "cp_retenue", mois)[0]:
        q = _somme(bulletins, "cp_retenue", mois)[0]
        L.append({"cle": "cp", "nom": "Congés", "paye": q, "attendu": v["cp"], "unite": "j", "ecart_e": 0.0,
                  "etat": "inconnu" if not connu else "ok" if q == v["cp"] else "moins", "e": 0.0})

    if not L:
        return {}

    # Le net tombe-t-il juste à partir du brut ?
    sup = sum(l["e"] for l in b["lignes"] if l["cle"] == "hs")
    divers = {c: sum(l["e"] for l in b["lignes"] if l["zone"] == "divers" and l["cle"] == c) for c in ("panier", "transport")}
    autres = sum(l["e"] for l in b["lignes"] if l["zone"] == "divers") - sum(divers.values())
    r = {**regl, "MUTUELLE": b["mutuelle"], "MUTUELLE_PATRON": b["mutuelle_patron"],
         "PREVOYANCE": b["prevoyance"] or 0.0, "IMPOT": b["impot_taux"]}
    net = net_depuis_brut(b["brut"], sup, divers["panier"], divers["transport"], r, autres)["net"]

    etats = [l["etat"] for l in L]
    manque = round(sum(l["ecart_e"] for l in L if l["etat"] == "moins"), 2)
    etat = "inconnu" if not connu else "moins" if "moins" in etats else "plus" if "plus" in etats else "ok"
    return {"mois": mois, "bulletin": pm, "net": b["net"], "brut": b["brut"], "etat": etat, "manque": manque,
            "surplus": round(sum(l["ecart_e"] for l in L if l["etat"] == "plus"), 2),
            "lignes": L, "net_recalcule": net, "net_juste": abs(net - b["net"]) <= 0.05,
            "officiel": officiel, "connus": v["connus"], "total": v["total"], "decalages": v["decalages"],
            "primes": [{"nom": l["nom"], "e": l["e"]} for l in b["lignes"]
                       if l["cle"] in ("ppi", "pasa", "test", "pressing", "autre") and l["e"] > 0]}
