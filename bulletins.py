#!/usr/bin/env python3
"""
bulletins.py — Lit les bulletins de paie en PDF.

Dépose tes PDF dans le dossier bulletins/ : ils sont lus au passage suivant.
Seuls les MONTANTS sont gardés, dans bulletins.json. Ton nom, ton matricule,
ton numéro de sécu et ton adresse ne sont jamais enregistrés.

    ./venv/bin/python bulletins.py            lit les nouveaux PDF de bulletins/
    ./venv/bin/python bulletins.py --tout     relit tout
"""

import hashlib
import io
import logging
import re
import sys
import unicodedata
from pathlib import Path

import stockage

logging.getLogger("pdfminer").setLevel(logging.ERROR)
log = logging.getLogger("planning_watch.bulletins")

FICHIER = "bulletins.json"
DOSSIER = "bulletins"
TAILLE_MAX = 5 * 1024 * 1024

MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
        "septembre", "octobre", "novembre", "decembre"]
NOMBRE = re.compile(r"^-?\d+(?:,\d+)?$")

# Bords droits des colonnes du tableau (le texte y est aligné à droite)
COL_QTE, COL_UNITE, COL_MONTANT, COL_PATRON = 294, 331, 376, 428
FIN_UTILE = 440          # au-delà : relevé d'absences du mois, sans intérêt ici

# Libellé du bulletin -> (clé interne, libellé affiché)
CLES = [
    (r"^SALAIRE DE BASE|^SALAIRE$", "base", "Salaire de base"),
    (r"^HEURES SUPPLEMENTAIRES", "hs", "Heures sup à 125 %"),
    (r"^HEURES CYCLEES", "hc", "Heures cyclées"),
    (r"^RETENUE ABSENCES? MALADIE", "ml", "Retenue maladie"),
    (r"^HEURES ABSENCES NON PAYEES", "anp", "Absence non payée"),
    (r"^MAJORATION NUIT", "nuit", "Majoration nuit"),
    (r"^MAJORATION DIMANCHE", "dimanche", "Majoration dimanche"),
    (r"^MAJORATION FERIE", "ferie", "Majoration férié"),
    (r"^RETENUE C(ONGE|P)", "cp_retenue", "Retenue congés"),
    (r"^PAIEMENT C(ONGE|P)", "cp_paiement", "Paiement congés"),
    (r"^PRIME PERFORMANCE", "ppi", "Prime de performance"),
    (r"^PRIME DECALAGE", "decalage", "Prime de décalage"),
    (r"^PRIME HABILLAGE", "habillage", "Prime d'habillage"),
    (r"^PRIME DE TEST", "test", "Prime de test"),
    (r"^PASA", "pasa", "13e mois (PASA)"),
    (r"^IND DE TRANSPORT", "transport", "Transport"),
    (r"^PANIER", "panier", "Paniers"),
    (r"^INDEMNITE DE PRESSING", "pressing", "Pressing"),
]


class BulletinIllisible(ValueError):
    """Le PDF n'est pas un bulletin reconnu. Message affiché à l'utilisateur."""


def _sans_accent(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _nb(s: str) -> float:
    return float(s.replace(",", "."))


def _lignes(page) -> list:
    """Reconstitue les lignes : (texte à gauche, {colonne: nombre})."""
    zone = page.crop((0, 0, min(FIN_UTILE, page.width), page.height))
    mots = sorted(zone.extract_words(x_tolerance=1.2, y_tolerance=2), key=lambda m: (m["top"], m["x0"]))
    rangs = []
    for m in mots:
        if rangs and abs(rangs[-1][0]["top"] - m["top"]) < 3:
            rangs[-1].append(m)
        else:
            rangs.append([m])
    out = []
    for rang in rangs:
        rang.sort(key=lambda m: m["x0"])
        texte, cols = [], {}
        for m in rang:
            if m["x1"] > 262 and NOMBRE.match(m["text"]):
                col = min((("q", COL_QTE), ("u", COL_UNITE), ("e", COL_MONTANT), ("p", COL_PATRON)),
                          key=lambda c: abs(c[1] - m["x1"]))[0]
                cols[col] = _nb(m["text"])
            else:
                texte.append(m["text"])
        out.append((" ".join(texte), cols))
    return out


def lire(source) -> dict:
    """Lit un bulletin (chemin ou octets) et renvoie ses montants, sans identité."""
    import pdfplumber
    try:
        if isinstance(source, (bytes, bytearray)):
            source = io.BytesIO(source)
        with pdfplumber.open(source) as doc:
            if len(doc.pages) > 6:
                raise BulletinIllisible("Ce PDF a trop de pages pour être un bulletin.")
            lignes = [l for p in doc.pages for l in _lignes(p)]
            tout = _sans_accent("\n".join(p.extract_text(x_tolerance=1.2) or "" for p in doc.pages))
    except BulletinIllisible:
        raise
    except Exception as e:
        raise BulletinIllisible("Ce fichier n'est pas un PDF lisible.") from e

    if not (re.search(r"BULLETIN\s+DE\s+PAIE", tout, re.I) and re.search(r"NET\s+A\s+PAYER", tout, re.I)):
        raise BulletinIllisible("Ce PDF n'est pas un bulletin de paie.")
    m = re.search(r"du\s*(\d{2})/(\d{2})/(20\d{2})\s*au", tout)
    if m:
        mois = f"{m[3]}-{m[2]}"
    else:
        m = re.search(r"MOIS\s*DE\s*:?\s*([A-Z]+)\s+(20\d{2})", tout.upper())
        if not m or m[1].lower() not in MOIS:
            raise BulletinIllisible("Impossible de trouver le mois de ce bulletin.")
        mois = f"{m[2]}-{MOIS.index(m[1].lower()) + 1:02d}"

    def entete(motif):
        r = re.search(motif, tout, re.I)
        return r[1] if r else None

    taux = entete(r"Taux\s*horaire\s*:?\s*(\d+,\d+)")
    b = {"mois": mois, "taux": _nb(taux) if taux else None, "coef": entete(r"Coef\.?\s*:?\s*(\d{2,3})"),
         "lignes": [], "brut": None, "cotisations": None, "exoneration": 0.0,
         "mutuelle": 0.0, "mutuelle_patron": 0.0, "prevoyance": None, "net_imposable": None,
         "impot_taux": 0.0, "impot": 0.0, "net_avant_impot": None, "net": None, "conges": {}}

    zone = None
    for texte, c in lignes:
        t = _sans_accent(texte).strip()
        T = t.upper()
        if T.startswith("ELEMENTS DE REVENU BRUT"):
            zone = "brut"; continue
        if T.startswith("SALAIRE BRUT"):
            zone = None; continue
        if T.startswith("REMBOURSEMENTS ET DEDUCTIONS"):
            zone = "divers"; continue
        if T.startswith("MONTANT NET A PAYER"):
            zone = None; continue
        if T.startswith("MONTANT BRUT"):
            b["brut"] = c.get("e"); continue
        if T.startswith("TOTAL DES COTISATIONS"):
            b["cotisations"] = -c.get("e", 0.0); continue
        if T.startswith("EXONERATIONS ET ALLEGEMENTS"):
            b["exoneration"] = c.get("e", 0.0); continue
        if T.startswith("COMPLEMENTAIRE SANTE"):
            b["mutuelle"], b["mutuelle_patron"] = -c.get("e", 0.0), c.get("p", 0.0); continue
        if T.startswith("PREVOYANCE COMPLEMENTAIRE"):
            b["prevoyance"] = c.get("u"); continue
        if zone and "e" in c:
            r = re.match(r"^RAP (20\d{2})(\d{2}) (.+)$", T)
            rappel, nom = (f"{r[1]}-{r[2]}", r[3]) if r else (None, T)
            if nom.startswith("RAP "):        # reliquat sans mois : informatif, à zéro
                continue
            cle, joli = next(((k, j) for motif, k, j in CLES if re.match(motif, nom)),
                             ("autre", nom.capitalize()))
            b["lignes"].append({"cle": cle, "nom": joli, "de": rappel, "zone": zone,
                                "q": c.get("q"), "u": c.get("u"), "e": c["e"]})

    # Bas du bulletin : les montants y sont dans d'autres colonnes, on lit le texte complet.
    N = r"(-?\d+,\d+)"

    def bas(motif, n=1):
        r = re.search(r"(?mi)^" + motif, tout)
        return _nb(r[n]) if r else None

    b["net_avant_impot"] = bas(r"MONTANT NET A PAYER AVANT IMPOT SUR LE REVENU " + N)
    b["net"] = bas(r"MONTANT NET A PAYER \(en Euros\) " + N)
    b["net_imposable"] = bas(rf"Montant net Imposable {N} {N} {N}", 3)
    pas = rf"IMPOT SUR LE REVENU PRELEVE A LA SOURCE {N} {N} {N}"
    b["impot_taux"], b["impot"] = bas(pas, 2) or 0.0, abs(bas(pas, 3) or 0.0)
    b["cumul_brut"] = bas(rf"BRUT {N} {N} COTISATIONS", 2)
    for cle, motif in (("encours", r"En ?cours"), ("legaux", r"Legaux"), ("suppl", r"Supplement\.?")):
        r = re.search(rf"{motif} {N} {N} {N}", tout, re.I)
        if r:
            b["conges"][cle] = {"droit": _nb(r[1]), "pris": _nb(r[2]), "solde": _nb(r[3])}

    if b["brut"] is None or b["net"] is None or not b["lignes"]:
        raise BulletinIllisible("Bulletin reconnu, mais ses montants sont illisibles.")
    somme = round(sum(l["e"] for l in b["lignes"] if l["zone"] == "brut"), 2)
    if abs(somme - b["brut"]) > 0.02:
        raise BulletinIllisible(f"Les lignes lues font {somme:.2f} € au lieu de {b['brut']:.2f} € : bulletin ignoré.")
    return b


def charger() -> dict:
    d = stockage.lire_json(FICHIER, {}) or {}
    return d.get("bulletins", {}) if isinstance(d, dict) else {}


def ajouter(b: dict) -> None:
    d = stockage.lire_json(FICHIER, {}) or {}
    d.setdefault("bulletins", {})[b["mois"]] = b
    d["bulletins"] = dict(sorted(d["bulletins"].items()))
    stockage.ecrire_json(FICHIER, d)


def importer_dossier(tout: bool = False) -> tuple:
    """Lit les PDF de bulletins/ pas encore lus. Renvoie (mois ajoutés, [(fichier, problème)])."""
    dossier = stockage.chemin(DOSSIER)
    if not dossier.is_dir():
        return [], []
    d = stockage.lire_json(FICHIER, {}) or {}
    vus = {} if tout else dict(d.get("lus", {}))
    ajoutes, soucis = [], []
    for f in sorted(dossier.iterdir()):
        if f.suffix.lower() != ".pdf" or not f.is_file():
            continue
        if f.stat().st_size > TAILLE_MAX:
            soucis.append((f.name, "fichier trop gros")); continue
        octets = f.read_bytes()
        empreinte = hashlib.sha256(octets).hexdigest()[:16]
        if empreinte in vus:
            continue
        try:
            b = lire(octets)
            ajouter(b)
            ajoutes.append(b["mois"])
            vus[empreinte] = b["mois"]
        except BulletinIllisible as e:
            soucis.append((f.name, str(e)))
            vus[empreinte] = None
    d = stockage.lire_json(FICHIER, {}) or {}
    d["lus"] = vus
    stockage.ecrire_json(FICHIER, d)
    return ajoutes, soucis


def main() -> int:
    if "--importer" in sys.argv:                 # utilisé par le dashboard (un seul fichier)
        f = Path(sys.argv[sys.argv.index("--importer") + 1])
        try:
            b = lire(f.read_bytes())
        except (BulletinIllisible, OSError) as e:
            print(f"ERREUR {e}")
            return 1
        ajouter(b)
        print(f"OK {b['mois']}")
        return 0
    ajoutes, soucis = importer_dossier("--tout" in sys.argv)
    for m in ajoutes:
        print(f"✓ bulletin {m}")
    for nom, pb in soucis:
        print(f"✗ {nom} : {pb}")
    if not ajoutes and not soucis:
        print("Rien de nouveau dans bulletins/.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
