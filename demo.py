#!/usr/bin/env python3
"""
demo.py — Données inventées, pour essayer le dashboard sans rien installer.

    ./venv/bin/python serve_dashboard.py --demo

L'agent, ses horaires, ses bulletins et ses notes n'existent pas. Tout est
écrit dans un dossier temporaire : tes vraies données ne sont pas touchées.
"""

import csv
import os
import random
from datetime import date, datetime, timedelta

import cycle_predict
import paie
import stockage

AUJOURDHUI = date.fromisoformat(os.environ["PW_DEMO_DATE"]) if os.getenv("PW_DEMO_DATE") else date.today()

BAREME = {"COEF": "E150", "TAUX_HORAIRE": 13.45, "PANIER": 6.87, "HABILLAGE": 2.16, "TRANSPORT": 2.6,
          "PRIME_DECALAGE": 26.0, "PPI": 25.0, "TREIZIEME": True, "MUTUELLE": 52.3, "MUTUELLE_PATRON": 52.3,
          "PREVOYANCE": 1.37, "IMPOT": 2.1, "CP_JOUR": 88.4}
REF_CYCLE = date(2025, 12, 29)

NOTES = [
    (1, "Bulletins de paie disponibles", True), (3, "Consigne : contrôle des bagages hors format", True),
    (6, "Changement des codes d'accès au 1er du mois", False), (9, "Congés d'été : ouverture des demandes", True),
    (13, "Procédure en cas de colis abandonné", True), (17, "Demandes d'acompte : date limite", False),
    (24, "Rappel sur le port de la tenue", False), (31, "Bulletins de paie disponibles", False),
    (38, "Effectifs renforcés pour les départs en vacances", False), (47, "Consigne : nouveau portique du terminal 2", True),
]


def _t(m: int) -> str:
    return f"{m // 60 % 24:02d}:{m % 60:02d}"


def _pdf(titre: str) -> bytes:
    """Un PDF d'une ligne, juste pour que le bouton « Ouvrir » serve à quelque chose."""
    t = titre.encode("cp1252", "replace").replace(b"(", b"[").replace(b")", b"]")
    flux = b"BT /F1 20 Tf 60 760 Td (" + t + b") Tj 0 -34 Td /F1 12 Tf (Document fictif de la d\xe9mo planning-watch.) Tj ET"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n" % len(flux) + flux + b"\nendstream",
            b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    out, pos = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        pos.append(len(out))
        out += b"%d 0 obj" % i + o + b"endobj\n"
    x = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in pos)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x


def _planning(rnd) -> dict:
    """{date: texte} sur 14 mois, jusqu'à la fin du cycle publié."""
    a = AUJOURDHUI
    p = cycle_predict.Predicteur(cycle_predict.lundi(a), 5)
    fin = REF_CYCLE + timedelta(27)
    while fin < a + timedelta(12):
        fin += timedelta(28)
    conges = a - timedelta(a.weekday() + 7 * 19)
    jours, d = {}, a - timedelta(430)
    while d <= fin:
        ecart = (a - d).days
        on = p.travaille(d) != (rnd.random() < 0.05)
        if conges <= d < conges + timedelta(14):
            txt = "CP OUVRABL"
        elif not on:
            txt = "OFF"
        elif ecart in (66, 67):
            txt = "ML"
        else:
            deb, f = p.plage(d)
            deb += rnd.choice((-30, 0, 0, 0, 30))
            f += rnd.choice((-30, 0, 0, 0, 0, 30))
            codes, x = [], rnd.random()
            if x < 0.05:
                f += rnd.choice((30, 60))
                codes.append("H+")
            elif x < 0.09:
                codes.append("=> PARIFS")
            elif x < 0.115 and ecart > 0:
                codes.append("DEC_48h")
            elif x < 0.13 and ecart > 0 and deb > 660:
                f += 60
                codes += ["H+", "RET_VOL"]
            txt = " ".join([f"{_t(deb)}-{_t(f)}"] + codes)
            if ecart == 190:
                txt = "09:00-13:00 FOR 13:00-16:30 FOR"
        jours[d] = txt
        d += timedelta(1)
    return jours


def _releves(jours: dict, regl: dict) -> dict:
    out = {"mois": {}, "jours": {}, "cycles": {}, "lus": {}}
    limite = AUJOURDHUI.replace(day=1) if AUJOURDHUI.day >= 8 else (AUJOURDHUI.replace(day=1) - timedelta(1)).replace(day=1)
    for d, txt in jours.items():
        if d >= limite:
            continue
        j = paie.jour_planning(d, txt, regl)
        plages = [[_t(a), _t(b)] for a, b in j.plages]
        out["jours"][d.isoformat()] = {
            "prevu": plages or ([["05:00", "12:30"]] if j.genre == "maladie" else []), "fait": plages,
            "h": round(j.heures, 3), "hp": round(j.heures, 3), "nuit": round(j.nuit, 3), "dimanche": round(j.dimanche, 3),
            "ferie": round(j.ferie, 3), "abs": round(j.absence, 3), "panier": int(j.travaille), "codes": j.codes}
        solde = (d.replace(day=28) + timedelta(days=28)).replace(day=25)        # le 25 du mois suivant
        out["mois"].setdefault(d.isoformat()[:7], {"edition": min(solde, AUJOURDHUI).isoformat() + "T08:00",
                                                   "total": None, "fichier": "demo"})
    return out


def _bulletins(jours: dict, regl: dict) -> dict:
    """Bulletins fabriqués avec le même moteur, sauf un où il manque une prime."""
    J = {d: paie.jour_planning(d, t, regl) for d, t in jours.items()}
    a, m = AUJOURDHUI.year, AUJOURDHUI.month
    if AUJOURDHUI.day < 25:
        a, m = paie.mois_avant(a, m)
    mois = []
    for _ in range(12):
        mois.append((a, m))
        a, m = paie.mois_avant(a, m)
    out, oubli = {}, False
    for n, (a, m) in enumerate(mois):
        va, vm = paie.mois_avant(a, m)
        v = paie.variables(J, va, vm, solidarite=False)
        cyc = paie.cycles_du_mois(J, va, vm, REF_CYCLE, 4)
        if not oubli and 1 <= n <= 5 and v["decalages"]:
            v["decalages"] = v["decalages"][1:]        # la prime « oubliée » par la paie
            oubli = True
        r = paie.bulletin(v, cyc, regl, regl, m, treizieme=True)
        de, base = paie.cle_mois(va, vm), paie.arrondi(regl["TAUX_HORAIRE"] * regl["HEURES_MOIS"])
        q = {"nuit": v["nuit"], "dimanche": v["dimanche"], "ferie": v["ferie"], "hs": r["sup"], "hc": r["cyclees"],
             "habillage": v["paniers"], "ml": v["maladie"], "panier": v["paniers"]}
        u = {"nuit": regl["TAUX_HORAIRE"] * .25, "habillage": regl["HABILLAGE"], "panier": regl["PANIER"]}
        L = []
        for l in r["lignes"]:
            if l["cle"] == "cp":
                ret = paie.arrondi(base / 26)
                L.append({"cle": "cp_retenue", "nom": "Retenue congés", "de": de, "zone": "brut", "q": v["cp"], "u": ret,
                          "e": -paie.arrondi(v["cp"] * ret)})
                L.append({"cle": "cp_paiement", "nom": "Paiement congés", "de": de, "zone": "brut", "q": v["cp"], "u": None,
                          "e": paie.arrondi(v["cp"] * regl["CP_JOUR"])})
                continue
            L.append({"cle": l["cle"], "nom": l["nom"], "de": None if l["cle"] in ("base", "pasa") else de, "zone": "brut",
                      "q": q.get(l["cle"]), "u": u.get(l["cle"]), "e": l["e"]})
        for l in r["ajouts"]:
            L.append({"cle": l["cle"], "nom": l["nom"], "de": de, "zone": "divers", "q": q.get(l["cle"]),
                      "u": u.get(l["cle"]), "e": l["e"]})
        k = paie.cle_mois(a, m)
        out[k] = {"mois": k, "taux": regl["TAUX_HORAIRE"], "coef": "150", "lignes": L, "brut": r["brut"],
                  "cotisations": r["total_cotisations"], "exoneration": 0.0, "mutuelle": regl["MUTUELLE"],
                  "mutuelle_patron": regl["MUTUELLE_PATRON"], "prevoyance": 1.37, "net_imposable": r["imposable"],
                  "impot_taux": regl["IMPOT"], "impot": r["impot"], "net_avant_impot": r["avant_impot"], "net": r["net"],
                  "cumul_brut": None, "conges": {"legaux": {"droit": 30.0, "pris": 12.0, "solde": 18.0},
                                                 "encours": {"droit": 17.5, "pris": 0.0, "solde": 17.5}}}
    return dict(sorted(out.items()))


def _historique(jours: dict, rnd) -> list:
    """Quelques changements vraisemblables sur les dernières semaines."""
    a, lignes = AUJOURDHUI, []
    fr = lambda d: d.strftime("%d/%m/%Y")
    publie = max(jours) - timedelta(27)
    vu = datetime.combine(min(a - timedelta(5), publie - timedelta(10)), datetime.min.time()) + timedelta(hours=17)
    for i in range(28):
        d = publie + timedelta(i)
        lignes.append((vu, d, "Planning non disponible actuellement", jours[d]))
    candidats = [d for d in sorted(jours) if a - timedelta(24) <= d <= a + timedelta(15) and paie.PLAGE.search(jours[d])]
    for d in rnd.sample(candidats, min(13, len(candidats))):
        avance = rnd.choice((1, 1, 3, 4, 6, 8, 10, 12, 15))
        quand = datetime.combine(d - timedelta(avance), datetime.min.time()) + timedelta(hours=rnd.choice((8, 12, 17, 21)))
        if quand.date() >= a:
            quand = datetime.combine(a - timedelta(rnd.randint(1, 6)), datetime.min.time()) + timedelta(hours=17)
        m = paie.PLAGE.search(jours[d])
        h1, m1, h2, m2 = map(int, m.groups())
        dec = rnd.choice((-60, -30, 30, 60, 90))
        lignes.append((quand, d, f"{_t(h1 * 60 + m1 + dec)}-{_t(h2 * 60 + m2 + dec)}", jours[d]))
    return [[q.strftime("%d/%m/%Y %H:%M"), fr(d), av, ap, "", "", ""] for q, d, av, ap in sorted(lignes)]


def preparer() -> None:
    rnd = random.Random(23)
    regl = {**BAREME, "MAJ_NUIT": 25.0, "MAJ_DIMANCHE": 50.0, "MAJ_FERIE": 100.0, "HEURES_MOIS": 151.67,
            "NUIT_DEBUT": 21, "NUIT_FIN": 6}
    jours = _planning(rnd)
    stockage.ecrire_json("reglages.json", {"valeurs": {**BAREME, "GCAL_ENABLED": True}})
    stockage.ecrire_json("releves.json", _releves(jours, regl))
    stockage.ecrire_json("bulletins.json", {"bulletins": _bulletins(jours, regl)})
    debut = (AUJOURDHUI.replace(day=1) - timedelta(1)).replace(day=1)
    stockage.ecrire_json("planning_state.json", {d.strftime("%d/%m/%Y"): t for d, t in jours.items() if d >= debut})
    with stockage.chemin("historique_complet.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["detecte_le", "jour_concerne", "avant", "apres", "delta_minutes", "type", "codes"])
        w.writerows(_historique(jours, rnd))
    notes = []
    for i, (ecart, titre, pdf) in enumerate(NOTES):
        q = datetime.combine(AUJOURDHUI - timedelta(ecart), datetime.min.time()) + timedelta(hours=(12, 17, 8, 21)[i % 4])
        nom = f"{q:%Y%m%d-%H%M%S}-{i:06d}.pdf"
        if pdf:
            stockage.ecrire_octets(stockage.chemin("notes_pdf") / nom, _pdf(titre))
        notes.append({"titre": titre, "date": q.strftime("%d/%m/%Y %H:%M"), "fichier": "", "pdf": nom if pdf else ""})
    stockage.ecrire_json("notes_historique.json", notes[::-1])


def maquiller(d: dict) -> None:
    """Complète ce qui dépend d'un vrai serveur : horaires de passage, connexions, journal."""
    maintenant = datetime.now()
    passages = [maintenant.replace(hour=h, minute=0, second=9, microsecond=0) for h in (8, 12, 17, 21)]
    dernier = max([p for p in passages if p <= maintenant] or [passages[-1] - timedelta(1)])
    q = dernier.isoformat(timespec="seconds")
    s = d["synchro"]
    s.update(ok=True, erreur=None, dernier=q, duree=9, cron=[480, 720, 1020, 1260], disque=41,
             version={"locale": s["version"]["locale"], "vu": q[:16], "disponible": False},
             journal=[{"t": q, "n": "INFO", "m": m} for m in (
                 "Connexion réussie.", "Aucune note non lue.", "56 jours extraits du planning.", "Aucun changement.",
                 "Passage terminé en 9 s.")])
    for c in s["connexions"].values():
        c["ok"] = True
        c["actif"] = True
