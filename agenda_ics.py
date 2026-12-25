#!/usr/bin/env python3
"""
agenda_ics.py — Le planning publié, au format que tous les agendas savent lire.

Une adresse secrète (/agenda/<jeton>.ics) à coller dans l'agenda du téléphone :
iPhone, Google Agenda, Outlook… Elle n'existe que si on la crée dans la page
Réglages, et la supprimer coupe l'accès tout de suite.
Les jours prédits n'y sont jamais : seulement ce qui est publié.
"""

import secrets
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import stockage

FICHIER = "agenda_ics.json"
PARIS = ZoneInfo("Europe/Paris")
PASSE = 35              # nombre de jours passés gardés dans l'agenda


def jeton() -> str:
    """Le jeton en service, ou une chaîne vide si l'abonnement n'est pas activé."""
    d = stockage.lire_json(FICHIER, {}) or {}
    j = d.get("jeton") if isinstance(d, dict) else None
    return j if isinstance(j, str) and len(j) >= 24 else ""


def creer() -> str:
    stockage.ecrire_json(FICHIER, {"jeton": secrets.token_urlsafe(24)})
    return jeton()


def supprimer() -> None:
    stockage.chemin(FICHIER).unlink(missing_ok=True)


def _texte(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _plier(ligne: str) -> str:
    """Le format limite les lignes à 75 octets : la suite commence par une espace."""
    out, courant, taille = [], "", 0
    for c in ligne:
        n = len(c.encode())
        if taille + n > 74:
            out.append(courant)
            courant, taille = " ", 1
        courant += c
        taille += n
    return "\r\n".join(out + [courant])


def _utc(d, minutes: int) -> str:
    """Minutes depuis minuit, heure de Paris -> heure universelle (été et hiver compris)."""
    t = datetime.combine(d, time()) + timedelta(minutes=minutes)
    return t.replace(tzinfo=PARIS).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _blocs(plages: list) -> list:
    """Regroupe les plages qui se suivent : « 14:00-15:30 15:30-22:30 » est un seul poste."""
    out = []
    for a, b in sorted(plages):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def generer(ctx, categorie, sens: dict) -> bytes:
    """`categorie(jour)` et `sens` (code -> explication) viennent de dashboard.py."""
    r = ctx.regl
    titre, lieu = r["GCAL_EVENT_TITLE"] or "Travail", r["GCAL_LOCATION"]
    rappels = [int(m) for m in str(r["GCAL_REMINDERS"]).split(",") if m.strip().isdigit()]
    tampon = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//planning-watch//planning//FR", "CALSCALE:GREGORIAN",
         "METHOD:PUBLISH", f"X-WR-CALNAME:{_texte(titre)}", "X-WR-TIMEZONE:Europe/Paris",
         "REFRESH-INTERVAL;VALUE=DURATION:PT2H", "X-PUBLISHED-TTL:PT2H"]

    def evenement(uid: str, dates: list, nom: str, note: str = "", alarmes=(), occupe: bool = True):
        L.extend(["BEGIN:VEVENT", f"UID:{uid}@planning-watch", f"DTSTAMP:{tampon}", *dates, f"SUMMARY:{_texte(nom)}"])
        if lieu and occupe:
            L.append(f"LOCATION:{_texte(lieu)}")
        if note:
            L.append(f"DESCRIPTION:{_texte(note)}")
        L.append(f"TRANSP:{'OPAQUE' if occupe else 'TRANSPARENT'}")
        for m in alarmes:
            L.extend(["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_texte(nom)}", f"TRIGGER:-PT{m}M", "END:VALARM"])
        L.append("END:VEVENT")

    conges = []
    for d in sorted(ctx.jours):
        j = ctx.jours[d]
        if j.source == "prevision" or d < ctx.auj - timedelta(days=PASSE):
            continue
        cat = categorie(j)
        if j.travaille and j.plages:
            nom = titre
            if cat == "fret" and r["GCAL_FRET"]:
                nom += " - FRET"
            elif cat == "formation":
                nom += " - Formation"
            note = "\n".join(f"{c} : {sens[c]}" for c in j.codes if sens.get(c))
            for i, (a, b) in enumerate(_blocs(j.plages)):
                evenement(f"{d.isoformat()}-{i}", [f"DTSTART:{_utc(d, a)}", f"DTEND:{_utc(d, b)}"], nom, note, rappels)
        elif cat == "cp" and r["GCAL_SYNC_CP"]:
            if conges and conges[-1][1] == d - timedelta(days=1):
                conges[-1][1] = d
            else:
                conges.append([d, d])
    for a, b in conges:             # des congés qui se suivent font un seul bandeau
        evenement(f"cp-{a.isoformat()}", [f"DTSTART;VALUE=DATE:{a:%Y%m%d}", f"DTEND;VALUE=DATE:{b + timedelta(days=1):%Y%m%d}"],
                  "Congés", alarmes=rappels if r["GCAL_RAPPEL_CP"] else (), occupe=False)
    L.append("END:VCALENDAR")
    return ("\r\n".join(_plier(x) for x in L) + "\r\n").encode()
