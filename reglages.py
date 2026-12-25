#!/usr/bin/env python3
"""
reglages.py — Réglages modifiables depuis le dashboard.

Priorité :  reglages.json  >  .env  >  valeur par défaut.

Aucun secret ici : identifiants, mots de passe, webhooks et jetons restent
dans le .env, sur le serveur. Le dashboard ne les affiche pas et ne peut pas
les modifier.

Les barèmes de paie ont une date d'effet : quand un taux change (nouvelle
grille, NAO, changement de coefficient), les mois d'avant restent calculés
avec l'ancien tarif.
"""

import os
import re
from datetime import date

import stockage

FICHIER = "reglages.json"

# Grille des minima conventionnels, prévention-sécurité (IDCC 1351), au
# 01/01/2026, base 151,67 h. Sert à proposer un taux quand on choisit son
# coefficient ; le vrai taux est celui écrit sur le bulletin.
GRILLE = {
    "annee": 2026,
    "exploitation": {120: 1883.85, 130: 1908.54, 140: 1965.78, 150: 2039.33, 160: 2152.09,
                     175: 2327.04, 190: 2502.06, 210: 2735.99, 230: 2969.36, 250: 3202.76},
    "maitrise": {150: 2234.30, 160: 2357.77, 170: 2480.93, 185: 2666.29, 200: 2851.20,
                 215: 3036.16, 235: 3282.88, 255: 3529.58, 275: 3776.29},
}


def _coefs():
    out = []
    for cat, lettre, nom in (("exploitation", "E", "agent"), ("maitrise", "M", "maîtrise")):
        for c, mensuel in GRILLE[cat].items():
            out.append({"v": f"{lettre}{c}", "t": f"{c} ({nom})", "taux": round(mensuel / 151.67 + 1e-9, 2)})
    out.append({"v": "autre", "t": "Autre / je ne sais pas", "taux": None})
    return out


def _r(cle, section, type_, libelle, defaut, aide="", unite="", mini=None, maxi=None,
       pas=None, env=None, choix=None, avance=False, date_effet=False):
    return {"cle": cle, "section": section, "type": type_, "libelle": libelle, "defaut": defaut,
            "aide": aide, "unite": unite, "min": mini, "max": maxi, "pas": pas, "env": env,
            "choix": choix, "avance": avance, "date_effet": date_effet}


SECTIONS = [
    {"id": "paie", "titre": "Barèmes de paie",
     "texte": "Recopie les valeurs de ton bulletin. Chacun a les siennes : coefficient, mutuelle, transport…"},
    {"id": "cycle", "titre": "Cycle de travail",
     "texte": "Sert à prédire tes jours et à calculer les heures sup."},
    {"id": "agenda", "titre": "Agenda", "texte": ""},
    {"id": "notifs", "titre": "Notifications", "texte": ""},
    {"id": "systeme", "titre": "Mises à jour", "texte": ""},
]

SCHEMA = [
    # --- Paie -------------------------------------------------------------
    _r("COEF", "paie", "choix", "Coefficient", "E160",
       "Écrit en haut du bulletin. Le taux horaire se remplit tout seul, vérifie-le quand même.",
       choix=_coefs(), date_effet=True),
    _r("TAUX_HORAIRE", "paie", "nombre", "Taux horaire", 14.19, "Taux brut de base, en haut du bulletin.",
       "€", 5, 100, 0.01, date_effet=True),
    _r("PANIER", "paie", "nombre", "Panier", 6.87, "Par jour travaillé.", "€", 0, 50, 0.01, date_effet=True),
    _r("HABILLAGE", "paie", "nombre", "Prime d'habillage", 2.16, "Par jour travaillé.", "€", 0, 50, 0.01,
       date_effet=True),
    _r("TRANSPORT", "paie", "nombre", "Transport", 2.03,
       "Par jour travaillé : la ligne « Ind de transport » divisée par le nombre de paniers.",
       "€", 0, 50, 0.01, date_effet=True),
    _r("PRIME_DECALAGE", "paie", "nombre", "Prime de décalage", 26.0,
       "Pour chaque code DEC_48h, V+ ou RET_VOL.", "€", 0, 500, 0.01, date_effet=True),
    _r("PPI", "paie", "nombre", "Prime de performance", 0.0,
       "En % du salaire de base, versée en janvier, avril, juillet et octobre. 0 = je n'en ai pas.",
       "%", 0, 100, 0.01, date_effet=True),
    _r("TREIZIEME", "paie", "bool", "13e mois (PASA) en novembre", True,
       "Un mois de salaire de base, à partir d'un an d'ancienneté."),
    _r("MUTUELLE", "paie", "nombre", "Mutuelle", 70.62,
       "Ta part par mois, ligne « Complémentaire Santé ». 0 si tu es dispensé.", "€", 0, 500, 0.01,
       date_effet=True),
    _r("IMPOT", "paie", "nombre", "Impôt à la source", 0.0, "Ton taux de prélèvement.", "%", 0, 60, 0.1,
       date_effet=True),
    _r("MAJ_NUIT", "paie", "nombre", "Majoration nuit", 25.0, "", "%", 0, 200, 0.5, avance=True, date_effet=True),
    _r("NUIT_DEBUT", "paie", "entier", "La nuit commence à", 21, "", "h", 18, 24, 1, avance=True),
    _r("NUIT_FIN", "paie", "entier", "La nuit finit à", 6, "", "h", 0, 10, 1, avance=True),
    _r("MAJ_DIMANCHE", "paie", "nombre", "Majoration dimanche", 50.0, "", "%", 0, 200, 0.5, avance=True,
       date_effet=True),
    _r("MAJ_FERIE", "paie", "nombre", "Majoration jour férié", 100.0, "S'ajoute à celle du dimanche.", "%",
       0, 300, 0.5, avance=True, date_effet=True),
    _r("SOLIDARITE", "paie", "bool", "Journée de solidarité sur le 1er férié travaillé", True,
       "Les 7 premières heures du premier férié travaillé de l'année ne sont pas majorées.", avance=True),
    _r("HEURES_MOIS", "paie", "nombre", "Heures par mois au contrat", 151.67, "151,67 h pour un temps plein.",
       "h", 20, 200, 0.01, avance=True, date_effet=True),
    _r("MUTUELLE_PATRON", "paie", "nombre", "Mutuelle, part employeur", 70.62,
       "Colonne « Employeur » de la même ligne. Compte dans la CSG.", "€", 0, 500, 0.01, avance=True,
       date_effet=True),
    _r("PREVOYANCE", "paie", "nombre", "Prévoyance", 1.37, "", "%", 0, 10, 0.01, avance=True, date_effet=True),
    _r("CP_JOUR", "paie", "nombre", "Valeur d'un jour de congé", 0.0,
       "Ligne « Paiement congé payé » divisée par le nombre de jours. 0 = salaire maintenu.", "€", 0, 500, 0.01,
       avance=True, date_effet=True),
    # --- Cycle ------------------------------------------------------------
    _r("CYCLE_LIGNE", "cycle", "choix", "Ta ligne de cycle cette semaine", "auto",
       "En automatique, elle est déduite de ton planning publié.",
       choix=[{"v": "auto", "t": "Automatique"}] + [{"v": str(i), "t": f"Ligne {i}"} for i in range(1, 9)]),
    _r("CYCLE_SEMAINES", "cycle", "choix", "Décompte des heures sup", "4",
       "Au-delà de 35 h par semaine en moyenne sur le cycle.",
       choix=[{"v": "4", "t": "Cycle 140 h (4 semaines)"}, {"v": "6", "t": "Cycle 210 h (6 semaines)"},
              {"v": "0", "t": "Ne pas calculer"}]),
    _r("CYCLE_DEBUT", "cycle", "date", "Un lundi où un cycle commence", "2025-12-29",
       "N'importe quel début de cycle, les autres s'en déduisent.", avance=True),
    # --- Agenda -----------------------------------------------------------
    _r("GCAL_ENABLED", "agenda", "bool", "Écrire directement dans Google Agenda", False,
       "Plus réactif, mais il faut un accès développeur Google : voir le mode d'emploi.", env="GCAL_ENABLED"),
    _r("GCAL_SYNC_CP", "agenda", "bool", "Y mettre aussi les congés", True, "", env="GCAL_SYNC_CP"),
    _r("GCAL_RAPPEL_CP", "agenda", "bool", "Rappels pendant les congés", False,
       "Désactivé = pas d'alerte quand tu es en repos.", env="GCAL_RAPPEL_CP"),
    _r("GCAL_REMINDERS", "agenda", "minutes", "Rappels avant la prise de poste", "30,60,120",
       "En minutes, séparés par des virgules. Vide = aucun rappel.", "min", env="GCAL_REMINDERS"),
    _r("GCAL_EVENT_TITLE", "agenda", "texte", "Titre des événements", "Travail", "", env="GCAL_EVENT_TITLE"),
    _r("GCAL_LOCATION", "agenda", "texte", "Lieu", "", "Utile pour l'itinéraire dans l'agenda.",
       env="GCAL_LOCATION"),
    _r("GCAL_FRET", "agenda", "bool", "Marquer les vacations fret", True,
       "En semaine, un poste qui finit à 22 h 30 est noté FRET, en rouge.", env="GCAL_FRET"),
    # --- Notifications ----------------------------------------------------
    _r("NOTIF_DISCORD", "notifs", "bool", "Alertes Discord", True, "", env="NOTIF_DISCORD"),
    _r("NOTIF_EMAIL", "notifs", "bool", "Alertes par email", True, "", env="NOTIF_EMAIL"),
    _r("DISCORD_PING_URGENT_ONLY", "notifs", "bool", "Me mentionner (@) seulement si c'est urgent", False,
       "Changement à moins de 48 h, annotation retirée ou jour déjà passé.", env="DISCORD_PING_URGENT_ONLY"),
    _r("NOTIFY_NEW_WEEKS", "notifs", "bool", "Prévenir quand un nouveau planning sort", True, "",
       env="NOTIFY_NEW_WEEKS"),
    _r("NOTES_AUTO_MARKLU", "notifs", "bool", "Valider les notes de service à ma place", False,
       "Clique « Pris en compte » sur le site. Tu reçois quand même la note.", env="NOTES_AUTO_MARKLU"),
    _r("AUTO_ACKNOWLEDGE", "notifs", "bool", "Valider les documents qui bloquent le planning", False,
       "Sans ça, le planning reste inaccessible jusqu'à ce que tu valides toi-même.", env="AUTO_ACKNOWLEDGE"),
    # --- Système ----------------------------------------------------------
    _r("MAJ_AUTO", "systeme", "bool", "Installer les mises à jour automatiquement", False,
       "Après un passage, si une nouvelle version est sortie sur GitHub."),
]

PAR_CLE = {r["cle"]: r for r in SCHEMA}
MOIS_RE = re.compile(r"^(20\d{2})-(0[1-9]|1[0-2])$")


class ReglageInvalide(ValueError):
    """Valeur refusée. Le message est affiché tel quel à l'utilisateur."""


def valider(cle: str, v):
    """Contrôle et convertit une valeur reçue. Lève ReglageInvalide si elle ne va pas."""
    r = PAR_CLE.get(cle)
    if r is None:
        raise ReglageInvalide("Réglage inconnu.")
    nom, t = r["libelle"], r["type"]
    if t == "bool":
        if isinstance(v, bool):
            return v
        raise ReglageInvalide(f"{nom} : choisis oui ou non.")
    if t in ("nombre", "entier"):
        if isinstance(v, bool):
            raise ReglageInvalide(f"{nom} : il faut un nombre.")
        s = str(v).strip().replace("\u202f", "").replace("\xa0", "").replace(" ", "").replace(",", ".")
        if not re.fullmatch(r"\d{1,6}(\.\d{1,4})?", s):
            raise ReglageInvalide(f"{nom} : il faut un nombre.")
        n = float(s)
        if not (r["min"] <= n <= r["max"]):
            raise ReglageInvalide(f"{nom} : entre {r['min']:g} et {r['max']:g} {r['unite']}".strip() + ".")
        if t == "entier":
            if n != int(n):
                raise ReglageInvalide(f"{nom} : il faut un nombre entier.")
            return int(n)
        return round(n, 4)
    s = str(v).strip()
    if t == "choix":
        if s not in {c["v"] for c in r["choix"]}:
            raise ReglageInvalide(f"{nom} : choix inconnu.")
        return s
    if t == "date":
        try:
            d = date.fromisoformat(s)
        except ValueError:
            raise ReglageInvalide(f"{nom} : date invalide.") from None
        if cle == "CYCLE_DEBUT" and d.weekday() != 0:
            raise ReglageInvalide(f"{nom} : il faut un lundi.")
        return d.isoformat()
    if t == "minutes":
        morceaux = [m.strip() for m in s.split(",") if m.strip()]
        if len(morceaux) > 5 or not all(m.isdigit() and int(m) <= 40320 for m in morceaux):
            raise ReglageInvalide(f"{nom} : des minutes séparées par des virgules, 5 au maximum.")
        return ",".join(str(int(m)) for m in morceaux)
    # texte libre : une ligne, sans caractère de contrôle
    if len(s) > 120 or any(ord(c) < 32 or ord(c) == 127 for c in s):
        raise ReglageInvalide(f"{nom} : 120 caractères maximum, sur une seule ligne.")
    return s


def _brut() -> dict:
    d = stockage.lire_json(FICHIER, {}) or {}
    return d if isinstance(d, dict) else {}


def _sain(cle, v):
    """Une valeur abîmée dans le fichier ne doit jamais bloquer le programme."""
    try:
        return valider(cle, v)
    except ReglageInvalide:
        return None


def _env(r):
    if not r["env"]:
        return None
    v = os.getenv(r["env"])
    if v is None or (v.strip() == "" and r["type"] != "minutes"):
        return None
    if r["type"] == "bool":
        return v.strip().lower() == "true"
    return _sain(r["cle"], v)


def valeurs() -> dict:
    """Valeurs en vigueur aujourd'hui (hors historique des barèmes)."""
    fixes = _brut().get("valeurs", {})
    out = {}
    for r in SCHEMA:
        v = _sain(r["cle"], fixes[r["cle"]]) if r["cle"] in fixes else None
        if v is None:
            v = _env(r)
        out[r["cle"]] = r["defaut"] if v is None else v
    out.update(bareme(date.today().strftime("%Y-%m"), out))
    return out


def periodes() -> list:
    """Changements de barème datés : [{'depuis': '2027-01', 'valeurs': {...}}], du plus ancien au plus récent."""
    out = []
    for p in _brut().get("periodes", []):
        if not isinstance(p, dict) or not MOIS_RE.match(str(p.get("depuis", ""))):
            continue
        vals = {k: _sain(k, v) for k, v in (p.get("valeurs") or {}).items()
                if k in PAR_CLE and PAR_CLE[k]["date_effet"]}
        out.append({"depuis": p["depuis"], "valeurs": {k: v for k, v in vals.items() if v is not None}})
    return sorted(out, key=lambda p: p["depuis"])


def bareme(mois: str, base: dict = None) -> dict:
    """Barème applicable à un mois donné ('AAAA-MM')."""
    if base is None:
        fixes = _brut().get("valeurs", {})
        base = {}
        for r in SCHEMA:
            v = _sain(r["cle"], fixes[r["cle"]]) if r["cle"] in fixes else None
            base[r["cle"]] = r["defaut"] if v is None else v
    out = {k: v for k, v in base.items() if PAR_CLE[k]["section"] == "paie"}
    for p in periodes():
        if p["depuis"] <= mois:
            out.update(p["valeurs"])
    return out


def paie_configuree() -> bool:
    b = _brut()
    return bool(b.get("periodes")) or any(PAR_CLE[k]["section"] == "paie" for k in b.get("valeurs", {}) if k in PAR_CLE)


def enregistrer(modifs: dict, depuis: str = None) -> dict:
    """
    Enregistre des réglages après contrôle de CHAQUE valeur (tout ou rien).
    `depuis` ('AAAA-MM') : date d'effet des barèmes modifiés. Sans date, la
    valeur vaut pour tous les mois, comme une simple correction.
    """
    if not isinstance(modifs, dict) or not modifs:
        raise ReglageInvalide("Rien à enregistrer.")
    propres = {k: valider(k, v) for k, v in modifs.items()}
    if depuis is not None and not MOIS_RE.match(str(depuis)):
        raise ReglageInvalide("Date d'effet invalide.")

    if propres.get("NUIT_DEBUT") is not None or propres.get("NUIT_FIN") is not None:
        actuel = {**valeurs(), **propres}
        if actuel["NUIT_DEBUT"] <= actuel["NUIT_FIN"]:
            raise ReglageInvalide("La nuit doit commencer le soir et finir le matin.")
    if "CYCLE_LIGNE" in propres:
        lundi = date.today().toordinal() - date.today().weekday()
        ancre = date.fromordinal(lundi).isoformat()
    else:
        ancre = None

    d = _brut()
    d.setdefault("valeurs", {})
    pers = {p["depuis"]: dict(p["valeurs"]) for p in periodes()}
    for k, v in propres.items():
        if depuis and PAR_CLE[k]["date_effet"]:
            pers.setdefault(depuis, {})[k] = v
            # une période plus récente qui redit l'ancienne valeur ne doit pas masquer la nouvelle
            for m in pers:
                if m > depuis:
                    pers[m].pop(k, None)
        else:
            d["valeurs"][k] = v
            if PAR_CLE[k]["date_effet"]:
                for m in pers:
                    pers[m].pop(k, None)
    d["periodes"] = [{"depuis": m, "valeurs": v} for m, v in sorted(pers.items()) if v]
    if ancre:
        d["cycle_ancre"] = ancre
    stockage.ecrire_json(FICHIER, d)
    return valeurs()


def supprimer_periode(depuis: str) -> dict:
    """Annule un changement de tarif daté : le tarif d'avant s'applique de nouveau."""
    d = _brut()
    restant = [p for p in periodes() if p["depuis"] != depuis]
    if len(restant) == len(periodes()):
        raise ReglageInvalide("Ce changement n'existe plus.")
    d["periodes"] = restant
    stockage.ecrire_json(FICHIER, d)
    return valeurs()


def cycle_force():
    """(lundi, ligne) si la ligne de cycle a été choisie à la main, sinon None."""
    d = _brut()
    ligne = str(d.get("valeurs", {}).get("CYCLE_LIGNE", "auto"))
    try:
        if ligne in {str(i) for i in range(1, 9)}:
            return date.fromisoformat(d["cycle_ancre"]), int(ligne)
    except (KeyError, ValueError):
        pass
    return None


def appliquer() -> None:
    """Reporte les réglages du dashboard sur les variables lues par planning_watch.py."""
    fixes = _brut().get("valeurs", {})
    for r in SCHEMA:
        if not r["env"] or r["cle"] not in fixes:
            continue
        v = _sain(r["cle"], fixes[r["cle"]])
        if v is None:
            continue
        os.environ[r["env"]] = ("true" if v else "false") if isinstance(v, bool) else str(v)
