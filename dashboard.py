#!/usr/bin/env python3
"""
dashboard.py — Prépare les données affichées par le dashboard.

La mise en page est dans static/ ; ici on ne fabrique que les chiffres. Le
serveur (serve_dashboard.py) appelle construire() à chaque ouverture, donc la
page reflète toujours les derniers fichiers et les derniers réglages.
"""

import os
import re
import shutil
import subprocess
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

import agenda_ics
import contexte
import maj_releves
import paie
import reglages
import stockage
import versions

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

CODES = {
    "H+": "Heures supplémentaires",
    "DEC_48h": "Planning changé à moins de 48 h : déclenche la prime de décalage",
    "V+": "Vacation ajoutée sur un repos : déclenche la prime de décalage",
    "RET_VOL": "Fin de poste repoussée par un vol en retard : déclenche la prime de décalage",
    "PM": "Planning modifié",
    "PARIFS": "Affecté au PARIF",
    "FOR": "Formation",
    "SOL": "Journée de solidarité : 7 h du férié sans majoration",
    "SCE_TEST": "Test de sûreté",
    "SMS_AUTO_MODIF_PLAN": "Changement annoncé par SMS",
    "PER": "Journée échangée, non travaillée",
    "ML": "Maladie",
    "ABS": "Absence",
    "CP": "Congé payé",
    "RETN": "Retard non payé",
    "DEPN": "Départ anticipé non payé",
}


def _hhmm(m: int) -> str:
    return f"{m // 60 % 24:02d}:{m % 60:02d}"


def categorie(j) -> str:
    """Famille de couleur d'une journée."""
    if j.genre == "travail" and j.plages:
        deb, fin = j.plages[0][0], j.plages[-1][1]
        # Le fret : un poste de semaine qui finit à 22 h 30
        if j.source != "prevision" and j.d.weekday() < 5 and fin == 22 * 60 + 30:
            return "fret"
        return "matin" if deb < 11 * 60 else "aprem"
    return j.genre


# ---------------------------------------------------------------------------
# Planning
# ---------------------------------------------------------------------------

def _jour(j, ctx) -> dict:
    o = {"d": j.d.isoformat(), "cat": categorie(j), "src": {"releve": "r" if j.definitif else "b", "planning": "p", "prevision": "v"}[j.source]}
    if j.plages and (j.travaille or j.genre == "maladie"):
        o.update(deb=_hhmm(j.plages[0][0]), fin=_hhmm(j.plages[-1][1]),
                 a=j.plages[0][0], b=j.plages[-1][1])
        if len(j.plages) > 1:
            o["blocs"] = [[_hhmm(a), _hhmm(b)] for a, b in j.plages]
    if j.travaille:
        o.update(h=round(j.heures, 2), n=round(j.nuit, 2))
    codes = [c for c in j.codes if c.upper() not in ("CP", "ML", "ABS")]
    if codes:
        o["codes"] = codes
    if j.genre in ("autre", "cp"):
        o["txt"] = j.texte
    if j.releve and j.d <= ctx.auj:
        o["rel"] = j.releve
    f = paie.ferie(j.d)
    if f:
        o["ferie"] = f
    return o


def _changements(ctx) -> dict:
    modifs, publications = [], defaultdict(list)
    for c in reversed(ctx.changements):
        ga, pa, ca = paie.lire_texte(c["avant"])
        gb, pb, cb = paie.lire_texte(c["apres"])
        if ga == "inconnu" and gb == "inconnu":
            continue
        if ga == "inconnu":
            publications[c["detecte"]].append(c["jour"])
            continue
        debuts = [p[0][0] for p in (pa, pb) if p]
        preavis = None
        if debuts:
            poste = datetime.combine(c["jour"], datetime.min.time()) + timedelta(minutes=min(debuts))
            preavis = round((poste - c["detecte"]).total_seconds() / 3600, 1)
        ajoutes = [x for x in cb if x not in ca]
        retires = [x for x in ca if x not in cb]
        if gb == "inconnu":
            genre = "retire"
        elif ga != "repos" and gb == "repos":
            genre = "libere"
        elif ga == "repos" and gb in paie.GENRES_TRAVAIL:
            genre = "ajoute"
        elif gb in ("absence", "maladie", "cp") and gb != ga:
            genre = gb
        elif pa == pb:
            genre = "code"
        else:
            genre = "horaire"
        delta = round((paie.compter(c["jour"], pb)[0] - paie.compter(c["jour"], pa)[0]) * 60) if pa and pb else None
        jour_passe = c["jour"] < c["detecte"].date()
        modifs.append({
            "vu": c["detecte"].isoformat(timespec="minutes"), "d": c["jour"].isoformat(),
            "avant": _court(c["avant"]), "apres": _court(c["apres"]), "genre": genre, "delta": delta or 0,
            "ajoutes": ajoutes, "retires": retires, "retro": jour_passe,
            "preavis": preavis if preavis is not None and not jour_passe else None,
            "court": bool(preavis is not None and 0 <= preavis < 48),
            "code48": any(x.upper() == "DEC_48H" for x in cb),
        })
    # On ne garde que les vraies parutions : un jour isolé publié à part n'annonce pas un nouveau planning
    pubs = [{"vu": k.isoformat(timespec="minutes"), "n": len(v), "du": min(v).isoformat(), "au": max(v).isoformat()}
            for k, v in publications.items()]
    return {"modifs": modifs, "publications": pubs}


def _court(v: str) -> str:
    v = re.sub(r"\s*=>\s*", " ", v or "").strip()
    return "non publié" if "non disponible" in v.lower() else v


def _prochaine_parution(ctx, publications: list):
    """Date probable du prochain planning, d'après l'avance habituelle des précédents."""
    avances = [(date.fromisoformat(p["du"]) - date.fromisoformat(p["vu"][:10])).days
               for p in publications if p["n"] >= 14]
    avances = [a for a in avances if 0 < a < 45]
    if not avances or not ctx.derniere_pub:
        return None
    prevu = ctx.derniere_pub + timedelta(1) - timedelta(sorted(avances)[len(avances) // 2])
    return prevu.isoformat() if prevu >= ctx.auj - timedelta(3) else None


def _planning(ctx) -> dict:
    a, m = paie.mois_avant(ctx.auj.year, ctx.auj.month)
    debut = date(a, m, 1)
    jours = [_jour(j, ctx) for d, j in sorted(ctx.jours.items()) if d >= debut and j.genre != "inconnu"]
    ch = _changements(ctx)
    fiab = ctx.reussite()
    p = ctx.predicteur
    return {
        "jours": jours, "publie_jusque": ctx.derniere_pub.isoformat() if ctx.derniere_pub else None,
        "modifs": ch["modifs"][:60], "publications": ch["publications"][:4],
        "parution": _prochaine_parution(ctx, ch["publications"]),
        "prediction": {"active": p is not None, "ligne": p.ligne(ctx.auj) if p else None,
                       "forcee": reglages.cycle_force() is not None,
                       "reussite": round(fiab * 100) if fiab is not None else None},
    }


# ---------------------------------------------------------------------------
# Paie
# ---------------------------------------------------------------------------

def _fiabilite(ctx, r) -> dict:
    v = r["variables"]
    if v["manquants"]:
        n = len(v["manquants"])
        return {"niveau": "faible", "titre": "Incomplet",
                "texte": f"{n} jour{'s' if n > 1 else ''} du mois {'sont inconnus' if n > 1 else 'est inconnu'} : le vrai montant sera plus élevé."}
    if v["prevus"]:
        n = v["prevus"]
        return {"niveau": "moyen", "titre": "Provisoire",
                "texte": f"{n} jour{'s' if n > 1 else ''} pas encore publié{'s' if n > 1 else ''} : "
                         "je les ai prédits avec ta rotation."}
    if v["a_verifier"]:
        return {"niveau": "moyen", "titre": "À vérifier",
                "texte": "Le planning contient un code que je ne connais pas : " + v["a_verifier"][0]["texte"] + "."}
    if v["releve"] == v["total"]:
        return {"niveau": "bon", "titre": "Relevé officiel", "texte": "Calculé sur ton relevé d'activité."}
    return {"niveau": "bon", "titre": "Planning complet",
            "texte": "Toutes les heures du mois sont connues."}


def _paie(ctx) -> dict:
    prochain = ctx.prochain_bulletin()
    suivant = paie.cle_mois(*paie.mois_apres(int(prochain[:4]), int(prochain[5:])))
    previsions = []
    for b in (prochain, suivant):
        r = ctx.prevision(b)
        if not r:
            continue
        v = r.pop("variables")
        r["compteurs"] = {k: v[k] for k in ("heures", "nuit", "dimanche", "ferie", "paniers", "cp", "connus",
                                            "prevus", "total", "jours_maladie", "jours_absence")}
        r["fiabilite"] = _fiabilite(ctx, {"variables": v})
        r["sans_ppi"] = None
        ppi = sum(l["e"] for l in r["lignes"] if l["cle"] == "ppi")
        if ppi:
            sup = sum(l["e"] for l in r["lignes"] if l["cle"] == "hs")
            r["sans_ppi"] = paie.net_depuis_brut(r["brut"] - ppi, sup, r["ajouts"][0]["e"], r["ajouts"][1]["e"],
                                                 ctx.bareme(b))["net"]
        r["alertes"] = []
        for d, j in sorted(ctx.jours.items()):
            if j.d.isoformat()[:7] == r["mois"] and j.genre == "absence" and j.source != "prevision":
                r["alertes"].append({"d": j.d.isoformat(), "texte": j.texte})
        previsions.append(r)

    controles = ctx.controles()
    verif = [c for c in controles if c["etat"] != "inconnu"]
    nets = [{"mois": k, "net": b["net"], "brut": b["brut"],
             "plus": [{"nom": l["nom"], "e": l["e"]} for l in b["lignes"] if l["cle"] in ("ppi", "pasa", "test")]}
            for k, b in sorted(ctx.bulletins.items())][-13:]
    dernier = max(ctx.bulletins) if ctx.bulletins else None
    sug = ctx.suggestions()
    return {
        "previsions": previsions, "controles": controles, "nets": nets,
        "conges": ctx.bulletins[dernier]["conges"] if dernier else {}, "dernier_bulletin": dernier,
        "configuree": reglages.paie_configuree(),
        "bilan": {"mois": len(verif), "justes": sum(c["etat"] == "ok" for c in verif),
                  "plus": sum(c["etat"] == "plus" for c in verif), "moins": sum(c["etat"] == "moins" for c in verif),
                  "manque": round(sum(c["manque"] for c in verif), 2)},
        "suggestions": sug,
    }


# ---------------------------------------------------------------------------
# Notes de service
# ---------------------------------------------------------------------------

def _categorie_note(titre: str) -> str:
    t = titre.lower()
    for cat, mots in (("paie", ("paie", "bulletin", "salaire", "acompte", "avance", "prime")),
                      ("codes", ("code", "badge")),
                      ("planning", ("planning", "horaire", "congé", "conge", "vacation", "effectif")),
                      ("consignes", ("consigne", "procédure", "procedure", "service", "pif", "parif", "contrôle",
                                     "controle", "sûreté", "surete", "sécurité"))):
        if any(m in t for m in mots):
            return cat
    return "autre"


def _notes() -> list:
    out = []
    for i, n in enumerate(stockage.lire_json("notes_historique.json", []) or []):
        try:
            quand = datetime.strptime(n.get("date", ""), "%d/%m/%Y %H:%M").isoformat(timespec="minutes")
        except ValueError:
            quand = None
        titre = str(n.get("titre") or "Document")
        pdf = str(n.get("pdf") or "")
        ok = bool(re.fullmatch(r"[0-9-]+\.pdf", pdf)) and (stockage.chemin("notes_pdf") / pdf).is_file()
        out.append({"id": i, "titre": titre, "quand": quand, "cat": _categorie_note(titre), "pdf": pdf if ok else None})
    out.sort(key=lambda n: (n["quand"] or "", n["id"]), reverse=True)
    return out[:200]


# ---------------------------------------------------------------------------
# Statistiques
# ---------------------------------------------------------------------------

def _stats(ctx, modifs: list) -> dict:
    depuis = ctx.auj - timedelta(days=365)
    connus = [j for d, j in sorted(ctx.jours.items()) if depuis <= d <= ctx.auj and j.source != "prevision"
              and j.genre != "inconnu"]
    # Présence au poste : pour chaque jour de semaine et chaque heure, part des semaines travaillées
    presence = [[0.0] * 24 for _ in range(7)]
    nb = [0] * 7
    for j in connus:
        nb[j.d.weekday()] += 1
        if not j.travaille:
            continue
        for a, b in j.plages:
            for h in range(a // 60, (b + 59) // 60):
                part = paie._commun(a, b, h * 60, h * 60 + 60) / 60
                presence[(j.d.weekday() + h // 24) % 7][h % 24] += part
    grille = [[round(100 * x / nb[i]) if nb[i] else 0 for x in presence[i]] for i in range(7)]

    par_mois = defaultdict(lambda: {"h": 0.0, "n": 0.0, "j": 0, "connus": 0})
    for d, j in ctx.jours.items():
        if j.source == "prevision" or j.genre == "inconnu" or d > ctx.auj:
            continue
        m = par_mois[d.isoformat()[:7]]
        m["connus"] += 1
        if j.travaille:
            m["h"] += j.heures
            m["n"] += j.nuit
            m["j"] += 1
    # Treize mois d'affilée : un mois dont il manque des jours reste affiché, sans chiffre
    mois, courant = [], ctx.auj.isoformat()[:7]
    if par_mois:
        a, m = ctx.auj.year, ctx.auj.month
        suite = []
        for _ in range(13):
            suite.append((a, m))
            a, m = paie.mois_avant(a, m)
        premier = min(par_mois)
        for a, m in reversed(suite):
            k = paie.cle_mois(a, m)
            if k < premier:
                continue
            v = par_mois[k]
            entier = v["connus"] >= (ctx.auj.day if k == courant else paie.calendar.monthrange(a, m)[1])
            mois.append({"mois": k, "h": round(v["h"], 1) if entier else None, "n": round(v["n"], 1), "j": v["j"],
                         "encours": k == courant})
        while mois and mois[0]["h"] is None:
            mois.pop(0)

    genres = Counter(categorie(j) for j in connus)
    codes, vus = Counter(), {}
    for j in connus:
        for c in j.codes:
            if c.upper() in ("CP", "N+2") or not re.fullmatch(r"[\w+]{1,24}", c):
                continue
            codes[c] += 1
            vus[c] = j.d.isoformat()
    we = defaultdict(bool)
    for j in connus:
        if j.d.weekday() >= 5:
            cle = j.d - timedelta(days=j.d.weekday())
            we[cle] = we[cle] or j.travaille

    tranches = Counter()
    for m in modifs:
        p = m["preavis"]
        tranches["retro" if m["retro"] else "nd" if p is None else "j2" if p < 48 else "j7" if p < 168
                 else "j14" if p < 336 else "plus"] += 1
    return {
        "depuis": connus[0].d.isoformat() if connus else None, "jours": len(connus),
        "presence": grille, "par_mois": mois, "genres": dict(genres),
        "codes": [{"code": c, "n": n, "sens": CODES.get(c, ""), "dernier": vus[c]} for c, n in codes.most_common(14)],
        "weekends": {"travailles": sum(we.values()), "total": len(we)},
        "modifs": {"n": len(modifs), "depuis": min((m["vu"] for m in modifs), default=None),
                   "jours": [sum(date.fromisoformat(m["d"]).weekday() == i for m in modifs) for i in range(7)],
                   "tombes": [sum(date.fromisoformat(m["vu"][:10]).weekday() == i for m in modifs) for i in range(7)],
                   "preavis": [tranches[k] for k in ("retro", "j2", "j7", "j14", "plus")]},
    }


# ---------------------------------------------------------------------------
# Synchro
# ---------------------------------------------------------------------------

def _heures_cron() -> list:
    """Heures de passage lues dans la crontab : [480, 720, …] en minutes. Vide si rien n'est programmé."""
    try:
        txt = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    out = set()
    for l in txt.splitlines():
        l = l.strip()
        if l.startswith("#") or "planning_watch.py" not in l:
            continue
        ch = l.split()
        if len(ch) < 6 or not re.fullmatch(r"\d{1,2}", ch[0]):
            continue
        for h in ch[1].split(","):
            if re.fullmatch(r"\d{1,2}", h):
                out.add(int(h) * 60 + int(ch[0]))
            else:
                r = re.fullmatch(r"(?:\*|(\d{1,2})-(\d{1,2}))(?:/(\d{1,2}))?", h)
                if r:
                    a, b, pas = int(r[1] or 0), int(r[2] or 23), int(r[3] or 1) or 1
                    out.update(x * 60 + int(ch[0]) for x in range(a, b + 1, pas))
    return sorted(out)


def journal(n: int = 60) -> list:
    """Dernières lignes du journal, sans adresse ni identifiant."""
    try:
        with stockage.chemin("planning_watch.log").open("rb") as f:
            f.seek(0, 2)
            debut = max(0, f.tell() - 24_000)
            f.seek(debut)
            lignes = f.read().decode("utf-8", "replace").splitlines()[1 if debut else 0:]
    except OSError:
        return []
    out = []
    for l in lignes[-n:]:
        m = re.match(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+ \[(\w+)\] (.*)", l)
        if not m or m[3].startswith("Détail technique"):       # celui-là reste dans planning_watch.log
            continue
        out.append({"t": m[1].replace(" ", "T"), "n": m[2], "m": nettoyer(m[3])[:300]})
    return out


def nettoyer(texte: str) -> str:
    texte = re.sub(r"https?://\S+", "[adresse]", stockage.masquer_webhooks(texte))
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", texte)


def _bulletins_manquants(bulletins: dict) -> list:
    """Les trous entre le premier et le dernier bulletin lus (13 derniers mois)."""
    if not bulletins:
        return []
    out, mois = [], max(bulletins)
    for _ in range(12):
        mois = paie.cle_mois(*paie.mois_avant(int(mois[:4]), int(mois[5:])))
        if mois < min(bulletins):
            break
        if mois not in bulletins:
            out.append(mois)
    return sorted(out)


def _synchro(ctx) -> dict:
    st = stockage.lire_json("status_stats.json", {}) or {}
    dernier = st.get("dernier_passage")
    if not dernier:
        try:
            dernier = datetime.fromtimestamp(stockage.chemin("planning_state.json").stat().st_mtime).isoformat(timespec="seconds")
        except OSError:
            dernier = None
    env = os.getenv
    regl = ctx.regl
    u = shutil.disk_usage(stockage.DONNEES)
    rel = ctx.releves.get("mois") or {}
    maj = stockage.lire_json("releves_maj.json", {}) or {}
    return {
        "ok": st.get("ok"), "erreur": nettoyer(st.get("erreur") or "") or None, "bloque": st.get("bloque"),
        "dernier": dernier, "duree": st.get("duree"), "jours": st.get("jours"),
        "notes_total": st.get("notes_total"), "cron": _heures_cron(),
        "connexions": {
            "site": {"ok": bool(env("SITE_URL") and env("SITE_LOGIN") and env("SITE_PASSWORD"))},
            "discord": {"ok": bool(env("DISCORD_WEBHOOK_URL")), "actif": regl["NOTIF_DISCORD"]},
            "email": {"ok": bool(env("SMTP_USER") and env("SMTP_PASSWORD") and env("EMAIL_TO")), "actif": regl["NOTIF_EMAIL"]},
            "agenda": {"ok": stockage.chemin("token.json").exists(),
                       "actif": regl["GCAL_ENABLED"],
                       "attente": len(stockage.lire_json("agenda_en_attente.json", []) or [])},
        },
        "releves": {"mois": sorted(rel)[-1] if rel else None, "n": len(rel), "maj": maj.get("le"),
                    "trouves": maj.get("trouves")},
        "bulletins": {"n": len(ctx.bulletins), "dernier": max(ctx.bulletins) if ctx.bulletins else None,
                      "manquants": _bulletins_manquants(ctx.bulletins)},
        "disque": round(100 * u.used / u.total),
        "abonnement": agenda_ics.jeton() or None,
        "journal": journal(), "version": versions.cache(),
    }


# ---------------------------------------------------------------------------
# Réglages
# ---------------------------------------------------------------------------

def _reglages(ctx) -> dict:
    return {"sections": reglages.SECTIONS, "schema": reglages.SCHEMA, "valeurs": ctx.regl,
            "periodes": reglages.periodes(), "grille_annee": reglages.GRILLE["annee"]}


def construire(aujourdhui: date = None) -> dict:
    ctx = contexte.Contexte(aujourdhui)
    planning = _planning(ctx)
    tous = _changements(ctx)["modifs"]
    return {"genere": datetime.now().isoformat(timespec="seconds"), "aujourdhui": ctx.auj.isoformat(),
            "planning": planning, "paie": _paie(ctx), "notes": _notes(), "stats": _stats(ctx, tous),
            "synchro": _synchro(ctx), "reglages": _reglages(ctx), "codes": CODES}


if __name__ == "__main__":
    import json
    print(json.dumps(construire(), ensure_ascii=False, indent=1))
