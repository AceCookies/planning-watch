#!/usr/bin/env python3
"""
planning_watch.py — Surveillance du planning sur le site du personnel.

Fonctionnalités :
  1. Connexion au site avec tes identifiants
  2. Gestion des documents bloquants ("prendre en compte") :
     téléchargement + envoi sur Discord, notification, validation auto en option
  3. Extraction du planning (date -> horaire)
  4. Comparaison avec la dernière version et notification Discord + Email
  5. Synchronisation avec Google Agenda
  6. Lecture des relevés et bulletins, pour le prévisionnel et le contrôle de paie

Lancé tout seul par cron (voir README), ou depuis le bouton du dashboard.
À la main :
    ./venv/bin/python planning_watch.py                      un passage complet
    ./venv/bin/python planning_watch.py --autoriser-google   connecter l'agenda
    ./venv/bin/python planning_watch.py --test site          tester la connexion
    ./venv/bin/python planning_watch.py --test discord       envoyer un message d'essai
    ./venv/bin/python planning_watch.py --test email         envoyer un mail d'essai
"""

import json
import logging
import os
import re
import shutil
import smtplib
import sys
import time
from datetime import datetime, time as dtime, timedelta
from email.mime.text import MIMEText
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

import reglages
import stockage

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SCRIPT_DIR = stockage.DONNEES
load_dotenv(SCRIPT_DIR / ".env")
reglages.appliquer()            # les réglages du dashboard passent avant le .env

BASE_URL = os.getenv("SITE_URL", "").rstrip("/")
# Adresse de secours, si le site déménage : le script bascule dessus tout seul
# quand SITE_URL ne répond plus.
SITE_URL_FALLBACK = os.getenv("SITE_URL_FALLBACK", "").rstrip("/")
LOGIN_PAGE = os.getenv("LOGIN_PAGE", "/")
PLANNING_PAGE = os.getenv("PLANNING_PAGE", "")

SITE_LOGIN = os.getenv("SITE_LOGIN", "")
SITE_PASSWORD = os.getenv("SITE_PASSWORD", "")

# Interrupteurs généraux (réglables depuis le dashboard)
NOTIF_DISCORD = os.getenv("NOTIF_DISCORD", "true").lower() == "true"
NOTIF_EMAIL = os.getenv("NOTIF_EMAIL", "true").lower() == "true"

# Webhook du channel "alertes planning"
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
# Webhook du channel dédié aux documents (peut être le même)
DISCORD_DOCS_WEBHOOK_URL = os.getenv("DISCORD_DOCS_WEBHOOK_URL") or DISCORD_WEBHOOK_URL
# Salon dédié aux nouvelles semaines publiées (si vide = salon principal)
DISCORD_NEWPLANNING_WEBHOOK_URL = os.getenv("DISCORD_NEWPLANNING_WEBHOOK_URL") or DISCORD_WEBHOOK_URL
# Ping Discord : ton ID utilisateur (mode dev > clic droit sur ton pseudo >
# Copier l'identifiant), ou "@here" / "@everyone"
DISCORD_PING = os.getenv("DISCORD_PING", "").strip()
# true = ping seulement pour les changements urgents (DEC_48h, annotation
# retirée, jour passé) ; false = ping à chaque changement
DISCORD_PING_URGENT_ONLY = os.getenv("DISCORD_PING_URGENT_ONLY", "false").lower() == "true"

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
EMAIL_TO = os.getenv("EMAIL_TO", "")

# --- Google Agenda ---
GCAL_ENABLED = os.getenv("GCAL_ENABLED", "false").lower() == "true"
GCAL_CALENDAR_ID = os.getenv("GCAL_CALENDAR_ID") or "primary"
# Méthode d'auth : "oauth" (compte Gmail perso, recommandé) ou "service_account"
GCAL_AUTH_METHOD = os.getenv("GCAL_AUTH_METHOD", "oauth").lower()
GCAL_SERVICE_ACCOUNT_FILE = os.getenv(
    "GCAL_SERVICE_ACCOUNT_FILE", str(SCRIPT_DIR / "service_account.json")
)
GCAL_OAUTH_CLIENT_FILE = os.getenv(
    "GCAL_OAUTH_CLIENT_FILE", str(SCRIPT_DIR / "oauth_client.json")
)
GCAL_OAUTH_TOKEN_FILE = os.getenv(
    "GCAL_OAUTH_TOKEN_FILE", str(SCRIPT_DIR / "token.json")
)
GCAL_TIMEZONE = os.getenv("GCAL_TIMEZONE", "Europe/Paris")
GCAL_EVENT_PREFIX = os.getenv("GCAL_EVENT_PREFIX", "🛡️ Travail")
GCAL_SYNC_CP = os.getenv("GCAL_SYNC_CP", "true").lower() == "true"
# Rappels pendant les congés : désactivés par défaut
GCAL_RAPPEL_CP = os.getenv("GCAL_RAPPEL_CP", "false").lower() == "true"
# Titre fixe, lieu et rappels des événements agenda
GCAL_EVENT_TITLE = os.getenv("GCAL_EVENT_TITLE") or "Travail"
GCAL_LOCATION = os.getenv("GCAL_LOCATION", "")
# Rappels avant l'événement, en minutes, séparés par des virgules
GCAL_REMINDERS = os.getenv("GCAL_REMINDERS", "30,60,120")
# Couleurs Google Agenda (colorId) : 11=rouge(Tomate) 6=orange(Mandarine)
# 5=jaune(Banane) 3=violet(Raisin) 10=vert(Basilic) 9=bleu(Myrtille)
GCAL_FRET = os.getenv("GCAL_FRET", "true").lower() == "true"
GCAL_COLOR_FRET = os.getenv("GCAL_COLOR_FRET", "11")   # rouge (fret)
GCAL_COLOR_FOR = os.getenv("GCAL_COLOR_FOR", "3")      # violet (formation)
GCAL_COLOR_HSUP = os.getenv("GCAL_COLOR_HSUP", "6")    # orange (heure sup)


def _gcal_reminders() -> dict:
    """Construit le bloc de rappels Google à partir de GCAL_REMINDERS."""
    mins = [int(m.strip()) for m in GCAL_REMINDERS.split(",") if m.strip().isdigit()]
    if not mins:
        return {"useDefault": False}
    return {"useDefault": False,
            "overrides": [{"method": "popup", "minutes": m} for m in mins]}

STATE_FILE = SCRIPT_DIR / "planning_state.json"
PENDING_ACK_FILE = SCRIPT_DIR / "pending_ack.txt"
LOG_FILE = SCRIPT_DIR / "planning_watch.log"
# Historique des changements rétroactifs (pour vérifier la fiche de paie)
RETRO_CSV = SCRIPT_DIR / "historique_retroactif.csv"
# Historique complet de TOUS les changements (alimente le dashboard)
HIST_COMPLET_CSV = SCRIPT_DIR / "historique_complet.csv"

NOTIFY_NEW_WEEKS = os.getenv("NOTIFY_NEW_WEEKS", "true").lower() == "true"

# Documents bloquants : false = notification, true = validation automatique
AUTO_ACKNOWLEDGE = os.getenv("AUTO_ACKNOWLEDGE", "false").lower() == "true"

ACK_PATTERNS = re.compile(r"prendre\s+en\s+compte|pris\s+connaissance|j'accepte|valider", re.I)

# --- Notes / documents internes (page "mes-notes") ---
NOTES_ENABLED = os.getenv("NOTES_ENABLED", "true").lower() == "true"
NOTES_LIST_URL = BASE_URL + "/personnel/v2/ajax/afficherNotes.php"
NOTES_MARKLU_URL = BASE_URL + "/personnel/v2/ajax/noteLue.php"
NOTES_DOC_CHEMIN = "/document/notes/?num="
NOTES_DOC_URL = os.getenv("NOTES_DOC_URL") or BASE_URL + NOTES_DOC_CHEMIN
NOTES_REFERER = BASE_URL + "/mes-informations-a-voir/mes-notes"
# Valider automatiquement "Pris en compte" (true) ou seulement notifier (false)
NOTES_AUTO_MARKLU = os.getenv("NOTES_AUTO_MARKLU", "false").lower() == "true"
# Fichier mémoire des notes déjà traitées (anti-doublon)
NOTES_SEEN_FILE = SCRIPT_DIR / "notes_seen.json"
# Historique des notes (titre + date) pour le dashboard
NOTES_HIST_FILE = SCRIPT_DIR / "notes_historique.json"
# PDF des notes, consultables depuis le dashboard (les plus récents seulement)
NOTES_PDF_DIR = SCRIPT_DIR / "notes_pdf"
NOTES_PDF_MAX = 80

# --- Message de statut (auto-mis à jour) ---
DISCORD_STATUS_WEBHOOK_URL = os.getenv("DISCORD_STATUS_WEBHOOK_URL", "")
STATUS_MSG_ID_FILE = SCRIPT_DIR / "status_message_id.txt"
STATUS_STATS_FILE = SCRIPT_DIR / "status_stats.json"
# Intervalle attendu entre deux passages, en minutes (pour l'affichage seulement)
STATUS_INTERVAL_MIN = int(os.getenv("STATUS_INTERVAL_MIN", "0"))
DOC_LINK_PATTERNS = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|png|jpe?g)(\?|$)|t[ée]l[ée]charg|download|/document", re.I)
UNAVAILABLE_MARKER = "planning non disponible"
DATE_RE = re.compile(r"\b(\d{2}/\d{2}/\d{4})\b")
TIME_RANGE_RE = re.compile(r"(\d{1,2})[:hH](\d{2})\s*-\s*(\d{1,2})[:hH](\d{2})")

MAX_DISCORD_FILE_SIZE = 24 * 1024 * 1024  # limite Discord ~25 Mo

# --- Annotations du planning (H+, DEC_48h, PARIFS, ...) ---
# Éditables dans annotations.json : ajoute simplement une entrée pour
# chaque nouveau code que tu découvres, pas besoin de toucher au script.
ANNOTATIONS_FILE = SCRIPT_DIR / "annotations.json"
DEFAULT_ANNOTATIONS = {
    "H+": {"emoji": "⏰", "label": "Heure(s) supplémentaire(s)", "short": "Heures supp", "urgent": False},
    "DEC_48h": {"emoji": "🚨", "label": "Changement de planning sous 48h", "short": "Changé <48h", "urgent": True},
    "PARIFS": {"emoji": "🚗", "label": "Affecté(e) au PARIF", "short": "PARIF", "urgent": False},
    "V+": {"emoji": "➕", "label": "Vacation ajoutée", "short": "Vacation +", "urgent": False},
    "RET_VOL": {"emoji": "✈️", "label": "Retard de vol", "short": "Retard vol", "urgent": False},
    "SOL": {"emoji": "🤝", "label": "Journée de solidarité", "short": "Solidarité", "urgent": False},
}


def load_annotations() -> dict:
    if ANNOTATIONS_FILE.exists():
        try:
            return json.loads(ANNOTATIONS_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return DEFAULT_ANNOTATIONS


ANNOTATIONS = load_annotations()


def _motif_code(code: str) -> str:
    """Le code doit être un mot entier : « FOR » ne doit pas matcher « FORFAIT »."""
    return r"(?<![\w+])" + re.escape(code) + r"(?![\w+])"


def find_annotations(value: str) -> list[tuple[str, dict]]:
    """Retourne les annotations présentes dans un horaire, ex: '14:00-23:00 DEC_48h H+'."""
    found = []
    for code, info in ANNOTATIONS.items():
        if re.search(_motif_code(code), value, re.I):
            found.append((code, info))
    return found


def explain(value: str) -> str:
    """Ajoute entre parenthèses la signification des annotations trouvées."""
    found = find_annotations(value)
    if not found:
        return value
    labels = ", ".join(f"{info.get('emoji', '')} {info['label']}".strip() for _, info in found)
    return f"{value} ({labels})"


def is_urgent(value: str) -> bool:
    return any(info.get("urgent") for _, info in find_annotations(value))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("planning_watch")


class SansSecret(logging.Filter):
    """Les messages d'erreur de Discord contiennent l'adresse du webhook : on la retire du journal."""

    def filter(self, record):
        record.msg, record.args = stockage.masquer_webhooks(record.getMessage()), ()
        return True


for _sortie in logging.getLogger().handlers:
    _sortie.addFilter(SansSecret())

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}


class InterstitialBlocked(Exception):
    """Un document bloque l'accès au planning (notification déjà envoyée)."""


# ---------------------------------------------------------------------------
# Connexion
# ---------------------------------------------------------------------------


def _url_repond(session: requests.Session, base: str) -> bool:
    """Vérifie qu'une URL de base répond et sert bien une page de login."""
    try:
        r = session.get(urljoin(base + "/", LOGIN_PAGE.lstrip("/")), timeout=20)
        if r.status_code != 200:
            return False
        txt = r.text.lower()
        return "mot de passe" in txt or "password" in txt or "login" in txt
    except Exception:
        return False


def detecter_url_active(session: requests.Session) -> None:
    """
    Teste l'URL principale, bascule sur le fallback si besoin.
    Met à jour BASE_URL et les URLs dérivées. Prévient sur Discord à la bascule.
    """
    global BASE_URL, NOTES_LIST_URL, NOTES_MARKLU_URL, NOTES_REFERER, NOTES_DOC_URL

    if not BASE_URL:
        raise RuntimeError("SITE_URL manque dans le fichier .env (l'adresse de ton site du personnel).")
    if _url_repond(session, BASE_URL):
        return  # l'URL principale marche, rien à faire

    # L'URL principale ne répond pas : on tente le fallback
    if SITE_URL_FALLBACK and SITE_URL_FALLBACK != BASE_URL and _url_repond(session, SITE_URL_FALLBACK):
        ancienne, nouvelle = BASE_URL, SITE_URL_FALLBACK
        BASE_URL = nouvelle
        NOTES_LIST_URL = BASE_URL + "/personnel/v2/ajax/afficherNotes.php"
        NOTES_MARKLU_URL = BASE_URL + "/personnel/v2/ajax/noteLue.php"
        NOTES_REFERER = BASE_URL + "/mes-informations-a-voir/mes-notes"
        if NOTES_DOC_URL.startswith(ancienne):
            NOTES_DOC_URL = BASE_URL + NOTES_DOC_CHEMIN
        log.warning("BASCULE URL : %s ne répond plus → %s", ancienne, nouvelle)
        msg = (
            f"{ping_prefix() + chr(10) if DISCORD_PING else ''}"
            f"🔀 **Changement d'URL détecté !**\n"
            f"L'ancienne adresse ne répond plus, bascule automatique vers :\n{nouvelle}\n\n"
            f"⚠️ Mets cette adresse dans `SITE_URL`, dans le `.env`, pour ne plus recevoir ce message."
        )
        notify_discord(msg)
        notify_email("🔀 Changement d'URL du site du personnel", msg)
    # Si aucune ne répond, on laisse login() lever l'erreur habituelle


def login(session: requests.Session) -> None:
    """Se connecte au site en détectant automatiquement le formulaire de login."""
    url = urljoin(BASE_URL + "/", LOGIN_PAGE.lstrip("/"))
    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    form = None
    for f in soup.find_all("form"):
        if f.find("input", {"type": "password"}):
            form = f
            break
    if form is None:
        raise RuntimeError("Formulaire de connexion introuvable sur la page de login.")

    payload = {}
    login_field_done = False
    for inp in form.find_all("input"):
        name = inp.get("name")
        if not name:
            continue
        itype = (inp.get("type") or "text").lower()
        if itype == "password":
            payload[name] = SITE_PASSWORD
        elif itype in ("text", "email") and not login_field_done:
            payload[name] = SITE_LOGIN
            login_field_done = True
        elif itype in ("hidden", "submit"):
            payload[name] = inp.get("value", "")

    action = form.get("action") or url
    post_url = urljoin(resp.url, action)

    resp = session.post(post_url, data=payload, timeout=30)
    resp.raise_for_status()

    if "Déconnexion" not in resp.text and "Deconnexion" not in resp.text:
        raise RuntimeError(
            "Le site du personnel refuse ton identifiant ou ton mot de passe. "
            "Si tu l'as changé, relance « bash installer.sh » sur le serveur."
        )
    log.info("Connexion réussie.")


# ---------------------------------------------------------------------------
# Documents bloquants ("prendre en compte")
# ---------------------------------------------------------------------------


def find_interstitial(html: str) -> dict | None:
    """
    Détecte une page 'document à prendre en compte'.

    Retourne None si la page contient bien le planning, sinon un dict avec
    le titre, le formulaire de validation et les liens vers les documents.
    """
    if len(DATE_RE.findall(html)) >= 5:
        return None  # la page contient déjà le planning

    soup = BeautifulSoup(html, "html.parser")

    for form in soup.find_all("form"):
        button = None
        for b in form.find_all(["button", "input"]):
            label = b.get_text(" ", strip=True) if b.name == "button" else (b.get("value") or "")
            if ACK_PATTERNS.search(label):
                button = b
                break
        if button is None:
            continue

        payload = {}
        for inp in form.find_all("input"):
            name = inp.get("name")
            if name and (inp.get("type") or "").lower() != "password":
                payload[name] = inp.get("value", "")
        if button.name == "button" and button.get("name"):
            payload[button["name"]] = button.get("value", "")

        title_tag = soup.find(["h1", "h2", "h3"])
        title = title_tag.get_text(" ", strip=True) if title_tag else "Document sans titre"

        # Liens vers le(s) document(s) joint(s) sur la page
        doc_links = []
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if DOC_LINK_PATTERNS.search(href):
                doc_links.append(urljoin(BASE_URL + "/", href))
        for tag in soup.find_all(["iframe", "embed", "object"]):
            src = tag.get("src") or tag.get("data")
            if src and DOC_LINK_PATTERNS.search(src):
                doc_links.append(urljoin(BASE_URL + "/", src))

        return {
            "title": title,
            "action": urljoin(BASE_URL + "/", form.get("action") or ""),
            "payload": payload,
            "doc_links": list(dict.fromkeys(doc_links)),  # dédoublonnés, ordre conservé
        }

    return None


def filename_from_response(url: str, resp: requests.Response) -> str:
    """Devine un nom de fichier depuis l'en-tête ou l'URL."""
    cd = resp.headers.get("Content-Disposition", "")
    m = re.search(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)"?', cd)
    if m:
        return unquote(m.group(1)).strip()
    name = Path(urlparse(url).path).name
    if name:
        return unquote(name)
    ctype = resp.headers.get("Content-Type", "")
    ext = ".pdf" if "pdf" in ctype else ".bin"
    return f"document{ext}"


def send_documents_to_discord(session: requests.Session, title: str, doc_links: list[str]) -> int:
    """Télécharge les documents et les poste dans le channel Discord dédié."""
    if not (NOTIF_DISCORD and DISCORD_DOCS_WEBHOOK_URL) or not doc_links:
        return 0
    sent = 0
    for link in doc_links[:10]:
        try:
            resp = session.get(link, timeout=60)
            resp.raise_for_status()
            content = resp.content
            # On ignore les réponses HTML (pages, pas des fichiers)
            if b"<html" in content[:500].lower():
                continue
            if len(content) > MAX_DISCORD_FILE_SIZE:
                notify_discord(
                    f"📎 Document « {title} » trop volumineux pour Discord "
                    f"({len(content)//1024//1024} Mo) : {link}",
                    webhook=DISCORD_DOCS_WEBHOOK_URL,
                )
                continue
            fname = filename_from_response(link, resp)
            r = requests.post(
                DISCORD_DOCS_WEBHOOK_URL,
                data={"content": f"📄 **{title}**"},
                files={"file": (fname, content)},
                timeout=60,
            )
            r.raise_for_status()
            sent += 1
            log.info("Document envoyé sur Discord : %s", fname)
        except Exception as e:
            log.error("Échec envoi document %s : %s", link, e)
    return sent


def handle_interstitial(session: requests.Session, interstitial: dict) -> None:
    """Gère une page de blocage : docs -> Discord, notification ou validation auto."""
    title = interstitial["title"]
    log.warning("Accès au planning bloqué par : %s", title)

    already_notified = (
        PENDING_ACK_FILE.exists()
        and PENDING_ACK_FILE.read_text(encoding="utf-8") == title
    )

    if not already_notified:
        nb_docs = send_documents_to_discord(session, title, interstitial["doc_links"])
        docs_info = f"\n📎 {nb_docs} document(s) envoyé(s) dans le channel documents." if nb_docs else ""
        if AUTO_ACKNOWLEDGE:
            msg = (
                f"📄 Document validé automatiquement : « {title} ».{docs_info}\n"
                "Pense quand même à le lire !"
            )
        else:
            msg = (
                f"📄 Un document/notification attend ta validation sur le site : « {title} ».{docs_info}\n"
                "Le planning est inaccessible tant que tu ne l'as pas pris en compte.\n"
                f"➡️ Connecte-toi ici pour le valider : {BASE_URL}"
            )
        if DISCORD_PING and not AUTO_ACKNOWLEDGE:
            msg = f"{ping_prefix()}\n{msg}"
        notify_discord(msg)
        notify_email("📄 Document sur le site du personnel", msg)
        PENDING_ACK_FILE.write_text(title, encoding="utf-8")
    else:
        log.info("Déjà notifié pour ce document.")

    if AUTO_ACKNOWLEDGE:
        log.info("AUTO_ACKNOWLEDGE actif : validation automatique de « %s »", title)
        ack = session.post(interstitial["action"], data=interstitial["payload"], timeout=30)
        ack.raise_for_status()
    else:
        raise InterstitialBlocked(title)


# ---------------------------------------------------------------------------
# Notes / documents internes
# ---------------------------------------------------------------------------

# Extrait chaque note : open_file('<fichier>', '<idNote>', <lu>, <flag>, '<verif>')
NOTE_RE = re.compile(
    r"open_file\('([^']+)',\s*'([^']+)',\s*(\d+),\s*(\d+),\s*'([^']*)'\)"
)
# Titre associé : le <h1> qui suit dans la même ligne de tableau
NOTE_TITLE_RE = re.compile(r"<h1>(.*?)</h1>", re.I | re.S)


def fetch_notes(session: requests.Session) -> list[dict]:
    """Récupère la liste des notes non lues via afficherNotes.php."""
    r = session.post(
        NOTES_LIST_URL,
        data={"nonLu": ""},
        headers={"X-Requested-With": "XMLHttpRequest", "Referer": NOTES_REFERER},
        timeout=30,
    )
    r.raise_for_status()
    html = r.text
    if "pas de notes" in html.lower():
        return []

    notes = []
    titles = NOTE_TITLE_RE.findall(html)
    for idx, m in enumerate(NOTE_RE.finditer(html)):
        fichier, id_note, lu, flag, verif = m.groups()
        titre = normalize(re.sub("<[^>]+>", "", titles[idx])) if idx < len(titles) else fichier
        notes.append({
            "fichier": fichier, "id": id_note, "lu": int(lu),
            "flag": flag, "verif": verif, "titre": titre,
        })
    return notes


def download_note_pdf(session: requests.Session, num: str, fichier: str = "") -> bytes | None:
    try:
        r = session.get(NOTES_DOC_URL + num, timeout=60)
        r.raise_for_status()
        if r.content[:4] == b"%PDF":
            log.info("PDF %s téléchargé (%d Ko).", fichier, len(r.content) // 1024)
            return r.content
        log.warning("Le fichier %s ne semble pas être un PDF (status %s, %d octets).",
                    fichier, r.status_code, len(r.content))
    except Exception as e:
        log.error("Téléchargement PDF %s échoué : %s", fichier, e)
    return None


def mark_note_read(session: requests.Session, id_note: str) -> bool:
    """Envoie le 'Pris en compte' (noteLue.php)."""
    try:
        r = session.post(
            NOTES_MARKLU_URL,
            data={"idNote": id_note},
            headers={"X-Requested-With": "XMLHttpRequest", "Referer": NOTES_REFERER},
            timeout=30,
        )
        r.raise_for_status()
        log.info("Note %s marquée comme lue.", id_note)
        return True
    except Exception as e:
        log.error("Validation note %s échouée : %s", id_note, e)
        return False


def archiver_pdf(note: dict, pdf: bytes | None) -> None:
    """Garde le PDF pour le dashboard, et fait le ménage dans les plus vieux."""
    if not pdf:
        return
    try:
        nom = f"{datetime.now():%Y%m%d-%H%M%S}-{abs(hash(note['id'])) % 10**6:06d}.pdf"
        stockage.ecrire_octets(NOTES_PDF_DIR / nom, pdf)
        note["pdf"] = nom
        for vieux in sorted(NOTES_PDF_DIR.glob("*.pdf"))[:-NOTES_PDF_MAX]:
            vieux.unlink(missing_ok=True)
    except OSError as e:
        log.error("PDF de la note non archivé : %s", e)


def send_note(session: requests.Session, note: dict) -> None:
    """Envoie une note sur Discord (+ email) avec le PDF en pièce jointe."""
    pdf = download_note_pdf(session, note["id"], note["fichier"])
    archiver_pdf(note, pdf)
    ping = ping_prefix() if DISCORD_PING else ""
    entete = f"{ping}\n" if ping else ""

    statut_valid = ""
    if NOTES_AUTO_MARKLU:
        ok = mark_note_read(session, note["id"])
        statut_valid = "\n✅ Validé automatiquement (« Pris en compte »)." if ok else \
                       "\n⚠️ Validation automatique échouée, à faire manuellement."
    else:
        statut_valid = f"\n➡️ À valider sur le site : {NOTES_REFERER}"

    msg = f"{entete}📄 **Nouveau document : {note['titre']}**{statut_valid}"

    # Discord : PDF en pièce jointe si dispo, sinon message seul
    if pdf and NOTIF_DISCORD and DISCORD_DOCS_WEBHOOK_URL and len(pdf) <= MAX_DISCORD_FILE_SIZE:
        try:
            payload = {"content": msg}
            if ping:
                payload["allowed_mentions"] = (
                    {"parse": ["everyone"]} if not ping.startswith("<@")
                    else {"users": [ping.strip("<@!>")]}
                )
            requests.post(
                DISCORD_DOCS_WEBHOOK_URL,
                data={"payload_json": json.dumps(payload)},
                files={"file": (note["fichier"], pdf, "application/pdf")},
                timeout=60,
            ).raise_for_status()
            log.info("Note '%s' envoyée sur Discord (PDF joint).", note["titre"])
        except Exception as e:
            log.error("Envoi Discord note échoué : %s", e)
            notify_discord(msg, webhook=DISCORD_DOCS_WEBHOOK_URL)
    else:
        notify_discord(msg + ("\n(PDF trop volumineux ou indisponible)" if not pdf else ""),
                       webhook=DISCORD_DOCS_WEBHOOK_URL)

    # Email avec PDF joint
    send_note_email(note, pdf, statut_valid)


def send_note_email(note: dict, pdf: bytes | None, statut: str) -> None:
    if not (NOTIF_EMAIL and SMTP_USER and SMTP_PASSWORD and EMAIL_TO):
        return
    from email.mime.multipart import MIMEMultipart
    from email.mime.application import MIMEApplication
    try:
        msg = MIMEMultipart()
        msg["Subject"] = f"📄 Nouveau document : {note['titre']}"
        msg["From"] = SMTP_USER
        msg["To"] = EMAIL_TO
        corps = f"Nouveau document sur le site du personnel : {note['titre']}{statut}"
        msg.attach(MIMEText(corps, "plain", "utf-8"))
        if pdf:
            part = MIMEApplication(pdf, _subtype="pdf")
            part.add_header("Content-Disposition", "attachment", filename=note["fichier"])
            msg.attach(part)
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        log.info("Note '%s' envoyée par email.", note["titre"])
    except Exception as e:
        log.error("Envoi email note échoué : %s", e)


def _enregistrer_note_historique(note: dict) -> None:
    """Ajoute une note (titre + date) à notes_historique.json pour le dashboard."""
    try:
        hist = stockage.lire_json(NOTES_HIST_FILE.name, []) or []
        hist.append({
            "titre": note.get("titre", "Document"),
            "date": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "fichier": note.get("fichier", ""),
            "pdf": note.get("pdf", ""),
        })
        stockage.ecrire_json(NOTES_HIST_FILE.name, hist)
    except Exception as e:
        log.error("Enregistrement note historique échoué : %s", e)


def check_documents(session: requests.Session) -> int:
    """Détecte les nouvelles notes non lues, les envoie et les valide."""
    if not NOTES_ENABLED:
        return 0
    try:
        notes = fetch_notes(session)
    except Exception as e:
        log.error("Récupération des notes échouée : %s", e)
        return 0

    if not notes:
        log.info("Aucune note non lue.")
        return 0

    seen = set()
    if NOTES_SEEN_FILE.exists():
        try:
            seen = set(json.loads(NOTES_SEEN_FILE.read_text(encoding="utf-8")))
        except Exception:
            seen = set()

    nouvelles = [n for n in notes if n["id"] not in seen]
    log.info("%d note(s) non lue(s), %d nouvelle(s).", len(notes), len(nouvelles))

    for note in nouvelles:
        log.info("Traitement note : %s", note["titre"])
        send_note(session, note)
        seen.add(note["id"])
        _enregistrer_note_historique(note)

        # Enregistré à chaque note : une coupure ne renvoie pas celles déjà traitées
        stockage.ecrire_json(NOTES_SEEN_FILE.name, sorted(seen))
    return len(nouvelles)


# ---------------------------------------------------------------------------
# Extraction du planning
# ---------------------------------------------------------------------------


def fetch_planning_html(session: requests.Session) -> str:
    if not PLANNING_PAGE:
        raise RuntimeError(
            "L'adresse de ton planning manque. Relance « bash installer.sh » sur le serveur."
        )
    url = urljoin(BASE_URL + "/", PLANNING_PAGE.lstrip("/"))

    for _ in range(5):  # tolère plusieurs documents à valider d'affilée
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
        html = resp.text

        interstitial = find_interstitial(html)
        if interstitial is None:
            PENDING_ACK_FILE.unlink(missing_ok=True)
            return html
        handle_interstitial(session, interstitial)

    raise RuntimeError("Trop de pages de validation successives, abandon.")


def parse_planning(html: str) -> dict:
    """Extrait le planning sous forme {date: horaire}."""
    soup = BeautifulSoup(html, "html.parser")
    planning = {}

    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        i = 0
        while i < len(rows):
            cells = rows[i].find_all(["td", "th"])
            texts = [c.get_text(" ", strip=True) for c in cells]
            dates = [DATE_RE.search(t).group(1) if DATE_RE.search(t) else None for t in texts]

            if sum(1 for d in dates if d) >= 5 and i + 1 < len(rows):
                value_cells = rows[i + 1].find_all(["td", "th"])
                values = [c.get_text(" ", strip=True) for c in value_cells]
                for d, v in zip(dates, values):
                    if d:
                        planning[d] = normalize(v)
                i += 2
            else:
                i += 1

    if not planning:
        raise RuntimeError(
            "Pas de planning à l'adresse enregistrée. "
            "Relance « bash installer.sh » sur le serveur et recopie l'adresse de la page."
        )
    return planning


def normalize(value: str) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    # Uniformise les heures : 4:00-23:00 -> 04:00-23:00
    value = re.sub(r"\b(\d):(\d{2})", r"0\1:\2", value)
    return value


JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
           "août", "septembre", "octobre", "novembre", "décembre"]


def date_lisible(date_str: str) -> str:
    """05/08/2026 -> 'mercredi 5 août'."""
    d = datetime.strptime(date_str, "%d/%m/%Y").date()
    return f"{JOURS_FR[d.weekday()]} {d.day} {MOIS_FR[d.month - 1]}"


def jours_restants(date_str: str) -> int:
    return (datetime.strptime(date_str, "%d/%m/%Y").date() - datetime.now().date()).days


def echeance(date_str: str) -> str:
    """Texte du type 'dans 3 jours' / 'demain' / 'il y a 5 jours'."""
    n = jours_restants(date_str)
    if n == 0:
        return "aujourd'hui"
    if n == 1:
        return "demain"
    if n == -1:
        return "hier"
    if n > 1:
        return f"dans {n} jours"
    return f"il y a {abs(n)} jours"


def is_unavailable(value: str) -> bool:
    return UNAVAILABLE_MARKER in value.lower()


# ---------------------------------------------------------------------------
# Comparaison
# ---------------------------------------------------------------------------


def sort_key(date_str: str):
    return datetime.strptime(date_str, "%d/%m/%Y")


def compare(old: dict, new: dict) -> list[tuple[str, str | None, str | None]]:
    """Retourne les changements sous forme (date, avant, après)."""
    changes = []
    for date in sorted(set(old) | set(new), key=sort_key):
        before = old.get(date)
        after = new.get(date)
        if before == after:
            continue
        if after is None:
            continue  # date sortie de l'affichage (passé), on ignore
        if before is None and is_unavailable(after):
            continue
        if before is not None and is_unavailable(before) and is_unavailable(after):
            continue
        changes.append((date, before, after))
    return changes


def shift_duration_minutes(value: str | None) -> int | None:
    """Durée d'une vacation en minutes, None si pas d'horaire."""
    if not value:
        return None
    m = TIME_RANGE_RE.search(value)
    if not m:
        return None
    h1, m1, h2, m2 = map(int, m.groups())
    start = h1 * 60 + m1
    end = h2 * 60 + m2
    if end <= start:
        end += 24 * 60  # passage minuit
    return end - start


def format_minutes_delta(delta: int) -> str:
    sign = "+" if delta > 0 else "-"
    h, m = divmod(abs(delta), 60)
    return f"{sign}{h}h{m:02d}"


def format_change(date: str, before: str | None, after: str) -> str:
    urgent = "🚨 " if is_urgent(after) else ""

    # Changement rétroactif : le jour est déjà passé
    is_retro = datetime.strptime(date, "%d/%m/%Y").date() < datetime.now().date()
    retro = "🕓 RÉTROACTIF · " if is_retro else ""

    if before is None:
        line = f"{urgent}🆕 {date} : {explain(after)}"
    elif is_unavailable(before):
        line = f"{urgent}📅 {date} : planning publié → {explain(after)}"
    elif is_unavailable(after):
        line = f"⚠️ {date} : {before} → planning retiré"
    else:
        line = f"{urgent}{retro}🔄 {date} : {before} → {explain(after)}"

        # Différence de temps de travail (utile pour vérifier la paie)
        d1, d2 = shift_duration_minutes(before), shift_duration_minutes(after)
        if d1 is not None and d2 is not None and d1 != d2:
            line += f" [{format_minutes_delta(d2 - d1)} de travail]"

    # Annotations retirées (ex : le H+ qui disparaît !)
    if before is not None:
        before_codes = {c for c, _ in find_annotations(before)}
        after_codes = {c for c, _ in find_annotations(after)}
        removed = before_codes - after_codes
        if removed:
            details = ", ".join(
                f"{c} ({ANNOTATIONS[c]['label']})" for c in sorted(removed)
            )
            line += f"\n   ❗ Annotation(s) retirée(s) : {details}"

    return line


# ---------------------------------------------------------------------------
# Mise en forme des notifications
# ---------------------------------------------------------------------------

COLOR_URGENT = 0xE74C3C   # rouge   : DEC_48h / annotation retirée
COLOR_RETRO = 0xE67E22    # orange  : changement sur un jour passé
COLOR_CHANGE = 0x3498DB   # bleu    : modification classique
COLOR_NEW = 0x2ECC71      # vert    : nouveau planning publié
COLOR_REMOVED = 0x95A5A6  # gris    : planning retiré


def est_publication(before: str | None) -> bool:
    """Jour qui n'avait pas encore de planning : il vient d'être publié, il n'a pas changé."""
    return before is None or is_unavailable(before)


def describe_change(date: str, before: str | None, after: str) -> dict:
    """Analyse un changement et retourne tous les éléments d'affichage."""
    retro = jours_restants(date) < 0
    removed_codes = []
    if before is not None and not is_unavailable(after):
        removed_codes = sorted(
            {c for c, _ in find_annotations(before)} - {c for c, _ in find_annotations(after)}
        )

    was_off = before is not None and before.strip().upper() == "OFF"
    now_off = after.strip().upper() == "OFF" or is_unavailable(after)

    if est_publication(before):
        # Le nouveau planning qui tombe : ce n'est pas une modification
        kind, titre, color = "nouveau", "Nouveau créneau", COLOR_NEW
    elif was_off:
        # Un repos qui devient travaillé, si : c'est même le changement qui compte le plus
        kind, titre, color = "ajoute", "Repos devenu travaillé", COLOR_CHANGE
        if shift_duration_minutes(after) is None:
            titre = "Repos modifié"
    elif now_off:
        kind, titre, color = "retire", "Créneau retiré", COLOR_REMOVED
        if after.strip().upper() == "OFF":
            titre = "Journée libérée"
    elif retro:
        kind, titre, color = "retro", "Modifié après coup", COLOR_RETRO
    else:
        kind, titre, color = "modifie", "Horaire modifié", COLOR_CHANGE

    if removed_codes and strip_annotations(before) == strip_annotations(after):
        titre = "Annotation retirée"
    if is_urgent(after) or removed_codes:
        color = COLOR_URGENT

    return {
        "date": date, "before": before, "after": after, "kind": kind,
        "titre": titre, "color": color, "retro": retro,
        "removed_codes": removed_codes,
    }


def heures_avant_poste(date_str: str, before: str | None, after: str | None, vu: datetime = None) -> float | None:
    """Heures entre la détection du changement et la prise de poste (la plus proche des deux)."""
    jour = datetime.strptime(date_str, "%d/%m/%Y")
    debuts = []
    for v in (before, after):
        m = TIME_RANGE_RE.search(v or "")
        if m:
            debuts.append(jour + timedelta(hours=int(m.group(1)), minutes=int(m.group(2))))
    if not debuts:
        return None
    return (min(debuts) - (vu or datetime.now())).total_seconds() / 3600


def change_lines(info: dict) -> list[str]:
    """Corps du message pour un changement, en lignes lisibles."""
    before, after, kind = info["before"], info["after"], info["after"]
    lines = []

    if info["kind"] == "nouveau":
        lines.append(f"**{strip_annotations(info['after'])}**")
    elif info["kind"] == "ajoute":
        lines.append(f"~~Repos~~ → **{strip_annotations(info['after'])}**")
    elif info["kind"] == "retire":
        lines.append(f"~~{strip_annotations(before)}~~ → *plus de créneau prévu*")
    else:
        h_before, h_after = strip_annotations(before), strip_annotations(info["after"])
        if h_before == h_after:
            lines.append(f"**{h_after}** *(horaire inchangé)*")
        else:
            lines.append(f"~~{h_before}~~ → **{h_after}**")
        d1 = shift_duration_minutes(before)
        d2 = shift_duration_minutes(info["after"])
        if d1 is not None and d2 is not None and d1 != d2:
            delta = d2 - d1
            mot = "de plus" if delta > 0 else "de moins"
            lines.append(f"⏱️ {format_minutes_delta(delta).lstrip('+-')} {mot} qu'annoncé")

    # Moins de 48 h de prévenance : ça compte pour la prime de décalage
    if before and not is_unavailable(before):
        h = heures_avant_poste(info["date"], before, info["after"])
        if h is not None and 0 <= h < 48:
            lines.append(f"⏱️ Prévenu {int(h)} h avant la prise de poste")
            if not re.search(r"DEC_48h", info["after"], re.I):
                lines.append("Pas de code DEC_48h affiché : c'est lui qui déclenche la prime de décalage")

    for code, ann in find_annotations(info["after"]):
        lines.append(f"{ann.get('emoji', '•')} {ann['label']}")

    for code in info["removed_codes"]:
        ann = ANNOTATIONS.get(code, {"label": code})
        lines.append(f"❗ **Retiré : {ann['label']}**")

    return lines


def strip_annotations(value: str | None) -> str:
    """Retire les codes du texte pour n'afficher que l'horaire."""
    if not value:
        return ""
    out = value
    for code in ANNOTATIONS:
        out = re.sub(_motif_code(code), "", out, flags=re.I)
    return normalize(out).strip("=> ·-").strip() or value


def build_embeds(changes: list[tuple], titre: str = "📋 Ton planning a changé",
                 quoi: str = "changement(s) sur ton planning") -> list[dict]:
    """Construit les embeds Discord : carte par jour, liste compacte au-delà de 9."""
    infos = [describe_change(*c) for c in changes]
    urgents = sum(1 for i in infos if i["color"] == COLOR_URGENT)
    retros = sum(1 for i in infos if i["retro"])

    embeds = []
    # Carte de synthèse
    resume = f"**{len(infos)}** {quoi}"
    extras = []
    if urgents:
        extras.append(f"🚨 {urgents} à vérifier")
    if retros:
        extras.append(f"🕓 {retros} sur des jours passés")
    if extras:
        resume += "\n" + " · ".join(extras)

    embeds.append({
        "title": titre,
        "description": resume,
        "color": COLOR_URGENT if urgents else COLOR_CHANGE,
        "footer": {"text": f"Vérifié le {datetime.now().strftime('%d/%m à %Hh%M')}"},
    })

    if len(infos) <= 9:
        # Peu de changements : une carte détaillée par jour
        for info in infos:
            embeds.append({
                "title": f"{date_lisible(info['date'])}",
                "description": "\n".join(change_lines(info)),
                "color": info["color"],
                "footer": {"text": f"{info['titre']} · {echeance(info['date'])}"},
            })
    else:
        # Beaucoup de changements : liste compacte (blocs de 20 lignes)
        for debut in range(0, len(infos), 20):
            lignes = []
            for info in infos[debut : debut + 20]:
                after = info["after"]
                if info["kind"] == "retire" or is_unavailable(after):
                    val = "❌ retiré"
                else:
                    val = strip_annotations(after)
                    codes = "".join(a.get("emoji", "") for _, a in find_annotations(after))
                    if codes:
                        val += " " + codes
                lignes.append(f"**{date_lisible(info['date'])}** — {val}")
            embeds.append({"description": "\n".join(lignes), "color": COLOR_NEW})
    return embeds


def build_email_body(changes: list[tuple], quoi: str = "changement(s) detecte(s) sur ton planning.") -> str:
    """Version texte lisible pour l'email (fallback des clients sans HTML)."""
    infos = [describe_change(*c) for c in changes]
    parts = [f"{len(infos)} {quoi}", ""]
    for info in infos:
        parts.append(f"--- {date_lisible(info['date'])} {info['date']} ({echeance(info['date'])})")
        parts.append(f"    {info['titre']}")
        for line in change_lines(info):
            clean = line.replace("**", "").replace("~~", "").replace("*", "")
            parts.append(f"    {clean}")
        parts.append("")
    parts.append(f"Verifie le {datetime.now().strftime('%d/%m/%Y a %Hh%M')}")
    return "\n".join(parts)


def _hx(color_int: int) -> str:
    """0xRRGGBB -> '#rrggbb'."""
    return f"#{color_int:06x}"


def build_email_html(changes: list[tuple], titre: str = "Ton planning a changé",
                     quoi: str = "changement(s) sur ton planning") -> str:
    """Version HTML embellie de l'email : bandeau + cartes colorées par jour."""
    import html as _html

    infos = [describe_change(*c) for c in changes]
    urgents = sum(1 for i in infos if i["color"] == COLOR_URGENT)
    retros = sum(1 for i in infos if i["retro"])

    # Sous-titre récap
    extras = []
    if urgents:
        extras.append(f"🚨 {urgents} à vérifier")
    if retros:
        extras.append(f"🕓 {retros} sur des jours passés")
    sous_titre = f"{len(infos)} {quoi}"
    if extras:
        sous_titre += " · " + " · ".join(extras)

    # Couleur du bandeau selon la gravité
    header_color = _hx(COLOR_URGENT if urgents else COLOR_CHANGE)

    cartes = []
    for info in infos:
        bord = _hx(info["color"])
        # Corps de la carte
        corps_lignes = []
        for line in change_lines(info):
            # markdown léger -> HTML
            t = _html.escape(line)
            t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
            t = re.sub(r"~~(.+?)~~", r'<span style="text-decoration:line-through;color:#999;">\1</span>', t)
            t = re.sub(r"\*(.+?)\*", r"<em>\1</em>", t)
            t = t.replace("→", '<span style="color:#888;">→</span>')
            corps_lignes.append(f'<div style="margin:4px 0;font-size:15px;color:#2c3e50;">{t}</div>')
        corps = "".join(corps_lignes)

        cartes.append(f"""
        <tr><td style="padding:0 20px 14px 20px;">
          <table width="100%" cellpadding="0" cellspacing="0"
                 style="background:#ffffff;border-radius:12px;border-left:5px solid {bord};
                        box-shadow:0 1px 3px rgba(0,0,0,0.08);overflow:hidden;">
            <tr><td style="padding:16px 18px;">
              <div style="font-size:17px;font-weight:700;color:#1a1a2e;text-transform:capitalize;">
                {_html.escape(date_lisible(info['date']))}
              </div>
              <div style="font-size:12px;color:#8a8a9a;margin:2px 0 10px 0;">
                {_html.escape(info['titre'])} · {_html.escape(echeance(info['date']))}
              </div>
              {corps}
            </td></tr>
          </table>
        </td></tr>""")

    maintenant = datetime.now().strftime("%d/%m/%Y à %Hh%M")

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head>
<body style="margin:0;padding:0;background:#f0f2f5;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background:#f0f2f5;padding:24px 0;">
    <tr><td align="center">
      <table width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;">

        <!-- Bandeau -->
        <tr><td style="padding:0 20px 18px 20px;">
          <table width="100%" cellpadding="0" cellspacing="0"
                 style="background:{header_color};border-radius:14px;">
            <tr><td style="padding:22px 24px;text-align:center;">
              <div style="font-size:30px;line-height:1;">🛡️</div>
              <div style="font-size:21px;font-weight:800;color:#ffffff;margin-top:8px;">
                {_html.escape(titre)}
              </div>
              <div style="font-size:14px;color:rgba(255,255,255,0.9);margin-top:6px;">
                {_html.escape(sous_titre)}
              </div>
            </td></tr>
          </table>
        </td></tr>

        <!-- Cartes -->
        {''.join(cartes)}

        <!-- Pied -->
        <tr><td style="padding:8px 20px 0 20px;text-align:center;">
          <div style="font-size:12px;color:#a0a0b0;">
            Vérifié le {maintenant} · 🤖 planning_watch
          </div>
        </td></tr>

      </table>
    </td></tr>
  </table>
</body></html>"""


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------


def notify_discord(message: str, webhook: str | None = None) -> None:
    url = webhook or DISCORD_WEBHOOK_URL
    if not (url and NOTIF_DISCORD):
        return
    try:
        for chunk_start in range(0, len(message), 1900):
            chunk = message[chunk_start : chunk_start + 1900]
            r = requests.post(url, json={"content": chunk}, timeout=30)
            r.raise_for_status()
        log.info("Notification Discord envoyée.")
    except Exception as e:
        log.error("Échec notification Discord : %s", e)


def ping_prefix() -> str:
    """Construit la mention Discord à partir de DISCORD_PING."""
    p = DISCORD_PING
    if not p:
        return ""
    if p in ("@here", "@everyone"):
        return p
    if p.startswith("<@") or p.startswith("@"):
        return p if p.startswith("<@") else f"<@{p.lstrip('@')}>"
    if p.isdigit():  # ID utilisateur brut
        return f"<@{p}>"
    return p


def notify_discord_embed(embeds: list[dict], webhook: str | None = None,
                         ping: bool = False) -> None:
    """Envoie des embeds Discord (max 10 par message), avec ping optionnel."""
    url = webhook or DISCORD_WEBHOOK_URL
    if not (url and NOTIF_DISCORD):
        return
    try:
        for i in range(0, len(embeds), 10):
            payload = {"embeds": embeds[i : i + 10]}
            if ping and i == 0:  # ping uniquement sur le premier message
                mention = ping_prefix()
                if mention:
                    payload["content"] = mention
                    # Autorise explicitement la mention (sinon Discord peut la muter)
                    if mention.startswith("<@"):
                        payload["allowed_mentions"] = {
                            "users": [mention.strip("<@!>")]
                        }
                    else:
                        payload["allowed_mentions"] = {"parse": ["everyone"]}
            r = requests.post(url, json=payload, timeout=30)
            r.raise_for_status()
        log.info("Notification Discord (embed) envoyée.")
    except Exception as e:
        log.error("Échec notification Discord : %s", e)


def notify_email(subject: str, body: str, html: str | None = None) -> None:
    if not (NOTIF_EMAIL and SMTP_USER and SMTP_PASSWORD and EMAIL_TO):
        return
    try:
        if html:
            from email.mime.multipart import MIMEMultipart
            msg = MIMEMultipart("alternative")
            msg.attach(MIMEText(body, "plain", "utf-8"))
            msg.attach(MIMEText(html, "html", "utf-8"))
        else:
            msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = subject
        msg["From"] = SMTP_USER
        msg["To"] = EMAIL_TO
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.send_message(msg)
        log.info("Notification email envoyée.")
    except Exception as e:
        log.error("Échec notification email : %s", e)


# ---------------------------------------------------------------------------
# Google Agenda
# ---------------------------------------------------------------------------


GCAL_SCOPES = ["https://www.googleapis.com/auth/calendar"]


def gcal_service(interactif: bool = False):
    from googleapiclient.discovery import build

    if GCAL_AUTH_METHOD == "service_account":
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_file(
            GCAL_SERVICE_ACCOUNT_FILE, scopes=GCAL_SCOPES,
        )
        return build("calendar", "v3", credentials=creds, cache_discovery=False)

    # --- OAuth (défaut, compte Gmail perso) ---
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    creds = None
    if Path(GCAL_OAUTH_TOKEN_FILE).exists():
        creds = Credentials.from_authorized_user_file(GCAL_OAUTH_TOKEN_FILE, GCAL_SCOPES)
    if not creds or not creds.valid:
        renouvele = False
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
                renouvele = True
            except Exception as e:
                log.warning("Renouvellement Google refusé : %s", e)
        if not renouvele:
            if not interactif:
                # Sans ça, le passage automatique attendrait un navigateur pour toujours.
                raise RuntimeError("l'autorisation Google a expiré")
            creds = _gcal_oauth_flow()
        stockage.ecrire_texte(Path(GCAL_OAUTH_TOKEN_FILE), creds.to_json())
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _gcal_oauth_flow():
    """Autorisation OAuth depuis un serveur sans écran (via un tunnel SSH)."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not Path(GCAL_OAUTH_CLIENT_FILE).exists():
        raise RuntimeError(
            f"Fichier OAuth manquant : {GCAL_OAUTH_CLIENT_FILE}. "
            "Télécharge-le depuis Google Cloud (voir le README)."
        )
    flow = InstalledAppFlow.from_client_secrets_file(GCAL_OAUTH_CLIENT_FILE, GCAL_SCOPES)
    port = int(os.getenv("GCAL_OAUTH_PORT", "8765"))
    creds = flow.run_local_server(
        host="localhost", port=port, open_browser=False,
        authorization_prompt_message=(
            "\n👉 Ouvre cette URL sur ton PC (tunnel SSH actif) :\n\n{url}\n"
        ),
        success_message="Autorisation reçue ! Reviens au terminal.",
    )
    return creds


def gcal_event_body(date_str: str, value: str) -> dict | None:
    """Construit l'événement Google Agenda pour une journée, ou None (OFF/ABS/etc.)."""
    day = datetime.strptime(date_str, "%d/%m/%Y").date()
    props = {"private": {"pw_date": date_str.replace("/", "-")}}
    val_up = value.strip().upper()

    rappels = _gcal_reminders()

    # ABS = absence -> pas d'événement (la ligne est retirée de l'agenda)
    if val_up.startswith("ABS"):
        return None

    m = TIME_RANGE_RE.search(value)
    if m:
        h1, m1, h2, m2 = map(int, m.groups())
        start = datetime.combine(day, dtime(h1, m1))
        end = datetime.combine(day, dtime(h2, m2))
        if end <= start:
            end += timedelta(days=1)  # vacation qui passe minuit

        # Détection des conditions spéciales
        has_for = bool(re.search(r"\bFOR\b", value, re.I))        # formation
        has_hsup = bool(re.search(r"H\+", value))                 # heure sup
        # FRET : un créneau lun-ven (weekday 0-4) qui finit à 22h30
        is_fret = GCAL_FRET and day.weekday() <= 4 and h2 == 22 and m2 == 30

        # Titre
        titre = f"{GCAL_EVENT_TITLE} - FRET" if is_fret else GCAL_EVENT_TITLE

        # Couleur (priorité : FRET > FOR > H+ > couleur par défaut de l'agenda)
        color = None
        if is_fret:
            color = GCAL_COLOR_FRET
        elif has_for:
            color = GCAL_COLOR_FOR
        elif has_hsup:
            color = GCAL_COLOR_HSUP

        # Description
        found = find_annotations(value)
        horaire = f"{h1:02d}:{m1:02d} - {h2:02d}:{m2:02d}"
        lignes = [f"🕐 Vacation : {horaire}"]
        if is_fret:
            lignes.append("📦 FRET")
        if found:
            lignes.append("")
            for _, info in found:
                lignes.append(f"{info.get('emoji', '•')} {info['label']}")
        lignes.append("")
        lignes.append("— sync automatique planning_watch")

        body = {
            "summary": titre,
            "location": GCAL_LOCATION,
            "description": "\n".join(lignes),
            "start": {"dateTime": start.isoformat(), "timeZone": GCAL_TIMEZONE},
            "end": {"dateTime": end.isoformat(), "timeZone": GCAL_TIMEZONE},
            "extendedProperties": props,
            "reminders": rappels,
        }
        if color:
            body["colorId"] = color
        return body

    if val_up.startswith("CP") and GCAL_SYNC_CP:
        return {
            "summary": f"{GCAL_EVENT_TITLE} — Congé (CP)",
            "location": GCAL_LOCATION,
            "description": f"{value}\n\n— sync automatique planning_watch",
            "start": {"date": day.isoformat()},
            "end": {"date": (day + timedelta(days=1)).isoformat()},
            "extendedProperties": props,
            "reminders": rappels if GCAL_RAPPEL_CP else {"useDefault": False},
        }

    return None  # OFF, planning non disponible, etc. -> pas d'événement


def gcal_sync(dates: list[str], planning: dict) -> list[str]:
    """
    Crée, met à jour ou supprime les événements des dates données.
    Renvoie les dates qui n'ont pas pu être synchronisées (retentées au passage suivant).
    """
    if not GCAL_ENABLED:
        return []
    probleme = None
    if not GCAL_CALENDAR_ID:
        probleme = "GCAL_CALENDAR_ID manque dans le .env"
    elif GCAL_AUTH_METHOD == "service_account" and not Path(GCAL_SERVICE_ACCOUNT_FILE).exists():
        probleme = "le fichier service_account.json manque"
    elif GCAL_AUTH_METHOD == "oauth" and not Path(GCAL_OAUTH_TOKEN_FILE).exists():
        probleme = "l'agenda n'est pas encore autorisé"
    else:
        try:
            service = gcal_service()
        except Exception as e:
            probleme = str(e)
    if probleme:
        log.error("Google Agenda : %s.", probleme)
        alerte_du_jour("agenda", f"📅 La synchro Google Agenda ne marche plus : {probleme}.\n"
                                 "Les alertes de planning continuent. Pour réparer, sur le serveur :\n"
                                 "`./venv/bin/python planning_watch.py --autoriser-google`")
        return dates

    rates = []
    for date_str in dates:
        value = planning.get(date_str)
        if value is None:
            continue
        try:
            existing = (
                service.events()
                .list(
                    calendarId=GCAL_CALENDAR_ID,
                    privateExtendedProperty=f"pw_date={date_str.replace('/', '-')}",
                    maxResults=5,
                    showDeleted=False,
                )
                .execute()
                .get("items", [])
            )
            body = gcal_event_body(date_str, value)

            if body is None:
                for ev in existing:
                    service.events().delete(
                        calendarId=GCAL_CALENDAR_ID, eventId=ev["id"]
                    ).execute()
                    log.info("GCal : événement supprimé pour le %s", date_str)
            elif existing:
                service.events().update(
                    calendarId=GCAL_CALENDAR_ID, eventId=existing[0]["id"], body=body
                ).execute()
                log.info("GCal : événement mis à jour pour le %s", date_str)
                for ev in existing[1:]:  # nettoie d'éventuels doublons
                    service.events().delete(
                        calendarId=GCAL_CALENDAR_ID, eventId=ev["id"]
                    ).execute()
            else:
                service.events().insert(
                    calendarId=GCAL_CALENDAR_ID, body=body
                ).execute()
                log.info("GCal : événement créé pour le %s", date_str)
        except Exception as e:
            log.error("GCal : erreur pour le %s : %s", date_str, e)
            rates.append(date_str)
    return rates


# ---------------------------------------------------------------------------
# Message de statut (auto-mis à jour)
# ---------------------------------------------------------------------------


def update_status(stats: dict) -> None:
    """Crée ou met à jour le message de statut Discord (édition en place)."""
    if not (DISCORD_STATUS_WEBHOOK_URL and NOTIF_DISCORD):
        return

    ok = stats.get("ok", True)
    now = datetime.now()

    fields = [
        {"name": "🔌 État",
         "value": "🟢 Opérationnel" if ok else "🔴 Erreur au dernier passage",
         "inline": True},
        {"name": "🕐 Dernière vérification",
         "value": now.strftime("%d/%m/%Y à %Hh%M"), "inline": True},
    ]
    if STATUS_INTERVAL_MIN > 0:
        prochaine = now + timedelta(minutes=STATUS_INTERVAL_MIN)
        fields.append({"name": "⏭️ Prochaine (théorique)",
                       "value": prochaine.strftime("%Hh%M"), "inline": True})

    fields.append({
        "name": "📅 Planning suivi",
        "value": (f"{stats.get('jours', 0)} jours\n"
                  f"dont {stats.get('publies', 0)} publiés"),
        "inline": True,
    })
    derniere = stats.get("derniere_modif")
    fields.append({
        "name": "🔄 Dernière modif détectée",
        "value": derniere or "aucune depuis le démarrage",
        "inline": True,
    })
    if stats.get("derniere_publication"):
        fields.append({"name": "🆕 Dernier planning publié", "value": stats["derniere_publication"], "inline": True})
    fields.append({
        "name": "📄 Documents traités",
        "value": f"{stats.get('notes_total', 0)} au total",
        "inline": True,
    })
    if stats.get("erreur"):
        fields.append({"name": "⚠️ Détail erreur",
                       "value": str(stats["erreur"])[:200], "inline": False})

    embed = {
        "title": "🛡️ Surveillance du planning — Statut",
        "description": ("Surveillance automatique du site du personnel.\n"
                        "Ce message se met à jour à chaque vérification."),
        "color": 0x2ECC71 if ok else 0xE74C3C,
        "fields": fields,
        "footer": {"text": "planning_watch • mis à jour"},
        "timestamp": now.astimezone().isoformat(),
    }

    # Édition du message existant, sinon création
    msg_id = None
    if STATUS_MSG_ID_FILE.exists():
        msg_id = STATUS_MSG_ID_FILE.read_text(encoding="utf-8").strip() or None

    try:
        if msg_id:
            r = requests.patch(
                f"{DISCORD_STATUS_WEBHOOK_URL}/messages/{msg_id}",
                json={"embeds": [embed]}, timeout=30,
            )
            if r.status_code == 404:  # message supprimé -> on en recrée un
                msg_id = None
            else:
                r.raise_for_status()
                return
        if not msg_id:
            r = requests.post(
                DISCORD_STATUS_WEBHOOK_URL + "?wait=true",
                json={"embeds": [embed]}, timeout=30,
            )
            r.raise_for_status()
            new_id = r.json().get("id")
            if new_id:
                STATUS_MSG_ID_FILE.write_text(str(new_id), encoding="utf-8")
                log.info("Message de statut créé (id %s).", new_id)
    except Exception as e:
        log.error("Mise à jour du statut échouée : %s", e)


# ---------------------------------------------------------------------------
# Historique des changements rétroactifs (vérification fiche de paie)
# ---------------------------------------------------------------------------


def log_retro_changes(changes: list[tuple[str, str | None, str | None]]) -> None:
    """Consigne dans un CSV les changements sur des jours déjà passés."""
    import csv

    today = datetime.now().date()
    retro = [
        (d, b, a)
        for d, b, a in changes
        if b is not None and datetime.strptime(d, "%d/%m/%Y").date() < today
    ]
    if not retro:
        return

    new_file = not RETRO_CSV.exists()
    with RETRO_CSV.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        if new_file:
            writer.writerow(
                ["detecte_le", "jour_concerne", "avant", "apres",
                 "delta_minutes", "annotations_retirees"]
            )
        for d, b, a in retro:
            d1, d2 = shift_duration_minutes(b), shift_duration_minutes(a)
            delta = (d2 - d1) if (d1 is not None and d2 is not None) else ""
            removed = ", ".join(
                sorted({c for c, _ in find_annotations(b)} - {c for c, _ in find_annotations(a or "")})
            )
            writer.writerow(
                [datetime.now().strftime("%d/%m/%Y %H:%M"), d, b, a, delta, removed]
            )
    log.info("%d changement(s) rétroactif(s) consigné(s) dans %s", len(retro), RETRO_CSV.name)


def log_all_changes(changes: list[tuple[str, str | None, str | None]]) -> None:
    """Consigne TOUS les changements dans historique_complet.csv (dashboard)."""
    import csv
    if not changes:
        return
    fields = ["detecte_le", "jour_concerne", "avant", "apres",
              "delta_minutes", "type", "codes"]
    new_file = not HIST_COMPLET_CSV.exists()
    maintenant = datetime.now().strftime("%d/%m/%Y %H:%M")
    # Écriture atomique : fichier temp puis remplacement (résiste au disque plein)
    tmp = HIST_COMPLET_CSV.with_suffix(".csv.tmp")
    existing = HIST_COMPLET_CSV.read_text(encoding="utf-8") if not new_file else ""
    lines = []
    for d, before, after in changes:
        info = describe_change(d, before, after)
        d1, d2 = shift_duration_minutes(before), shift_duration_minutes(after)
        delta = (d2 - d1) if (d1 is not None and d2 is not None) else ""
        codes = " ".join(c for c, _ in find_annotations(after or ""))
        lines.append([maintenant, d, before or "", after or "",
                      delta, info["kind"], codes])
    try:
        with tmp.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, delimiter=";")
            if new_file:
                w.writerow(fields)
                f.write("")
            else:
                f.write(existing if existing.endswith("\n") or not existing else existing + "\n")
            for row in lines:
                w.writerow(row)
        tmp.replace(HIST_COMPLET_CSV)
        log.info("%d changement(s) consigné(s) dans %s", len(lines), HIST_COMPLET_CSV.name)
    except Exception as e:
        log.error("Écriture historique complet échouée : %s", e)
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Entretien : alertes système, paie, verrou
# ---------------------------------------------------------------------------

ALERTES_FILE = "alertes_systeme.json"
AGENDA_ATTENTE_FILE = "agenda_en_attente.json"
RELEVES_MAJ_FILE = "releves_maj.json"


def alerte_du_jour(sujet: str, message: str) -> None:
    """Prévient d'un souci technique, une fois par jour et par sujet au maximum."""
    vues = stockage.lire_json(ALERTES_FILE, {}) or {}
    auj = datetime.now().strftime("%Y-%m-%d")
    if vues.get(sujet) == auj:
        return
    notify_discord(message)
    notify_email("⚠️ planning-watch a besoin de toi", message.replace("`", ""))
    vues[sujet] = auj
    try:
        stockage.ecrire_json(ALERTES_FILE, vues)
    except OSError:
        pass


def entretien_paie(session: requests.Session) -> None:
    """Relit les bulletins déposés, et va chercher les relevés d'activité une fois par semaine."""
    try:
        import bulletins
        ajoutes, soucis = bulletins.importer_dossier()
        for m in ajoutes:
            log.info("Bulletin %s lu.", m)
        for nom, pb in soucis:
            log.warning("Bulletin %s ignoré : %s", nom, pb)
    except Exception as e:
        log.error("Lecture des bulletins échouée : %s", e)

    try:
        import maj_releves
        dernier = (stockage.lire_json(RELEVES_MAJ_FILE, {}) or {}).get("le", "")
        mois_dernier = (datetime.now().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        manque = mois_dernier not in (maj_releves.charger().get("mois") or {})
        age = (datetime.now() - datetime.fromisoformat(dernier)).days if dernier else 999
        if age >= 7 or (manque and age >= 1):
            trouves, lus = maj_releves.mettre_a_jour(session, BASE_URL)
            stockage.ecrire_json(RELEVES_MAJ_FILE, {"le": datetime.now().isoformat(timespec="minutes"),
                                                    "trouves": trouves})
            log.info("Relevés d'activité : %d sur le site, %d nouveau(x) ou modifié(s).", trouves, lus)
    except Exception as e:
        log.error("Récupération des relevés échouée : %s", e)


def surveiller_disque() -> None:
    try:
        u = shutil.disk_usage(SCRIPT_DIR)
        plein = 100 * u.used / u.total
        if plein >= 92:
            alerte_du_jour("disque", f"💾 Le disque du serveur est plein à {plein:.0f} % "
                                     f"({u.free / 1e9:.1f} Go libres). À 100 %, la surveillance s'arrête.")
    except OSError:
        pass
    # cron.log grossit sans fin : on ne garde que la fin
    journal = SCRIPT_DIR / "cron.log"
    try:
        if journal.stat().st_size > 3_000_000:
            fin = journal.read_bytes()[-300_000:]
            with journal.open("r+b") as f:
                f.write(fin)
                f.truncate()
    except OSError:
        pass


def prendre_verrou():
    """Empêche deux passages en même temps (cron + bouton du dashboard)."""
    try:
        import fcntl
    except ImportError:             # Windows : pas de cron, pas de risque
        return True
    f = open(SCRIPT_DIR / ".verrou", "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def charger_etat() -> dict | None:
    """Dernier planning connu. None si c'est le premier passage."""
    etat = stockage.lire_json(STATE_FILE.name)
    if isinstance(etat, dict) and etat:
        return etat
    if STATE_FILE.exists():
        # Fichier vide ou abîmé (disque plein, coupure) : on repart de l'archive
        import contexte
        secours = stockage.lire_json(contexte.ARCHIVE)
        if secours:
            log.warning("planning_state.json illisible : reprise depuis l'archive.")
            return secours
    return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def expliquer(e: Exception) -> str:
    """Une erreur technique, dite simplement (le détail complet est dans le journal)."""
    if isinstance(e, requests.Timeout):
        return "Le site du personnel met trop de temps à répondre. Je réessaie au prochain passage."
    if isinstance(e, requests.HTTPError) and e.response is not None:
        code = e.response.status_code
        if code >= 500:
            return f"Le site du personnel est en panne (erreur {code}). Je réessaie au prochain passage."
        return f"Le site du personnel a refusé la demande (erreur {code}). L'adresse a peut-être changé."
    if isinstance(e, requests.ConnectionError):
        return "Le site du personnel ne répond pas : panne, maintenance, ou adresse changée."
    if isinstance(e, requests.exceptions.MissingSchema):
        return "SITE_URL est mal écrit dans le .env : il doit commencer par https://"
    if isinstance(e, RuntimeError):
        return str(e)
    return f"Erreur inattendue ({type(e).__name__}). Le détail est dans le journal."


def load_status_stats() -> dict:
    return stockage.lire_json(STATUS_STATS_FILE.name, {}) or {}


def main() -> int:
    if not SITE_LOGIN or not SITE_PASSWORD:
        log.error("SITE_LOGIN / SITE_PASSWORD manquants dans .env")
        return 1
    verrou = prendre_verrou()
    if verrou is None:
        log.info("Un passage est déjà en cours, celui-ci s'arrête là.")
        return 3

    debut = time.monotonic()
    session = requests.Session()
    session.headers.update(HEADERS)

    stats = load_status_stats()  # conserve l'historique entre les passages
    stats["dernier_passage"] = datetime.now().isoformat(timespec="seconds")

    try:
        detecter_url_active(session)  # bascule auto si l'URL a changé
        login(session)
        notes_traitees = check_documents(session)
        stats["notes_total"] = stats.get("notes_total", 0) + (notes_traitees or 0)
        html = fetch_planning_html(session)
        new_planning = parse_planning(html)
    except InterstitialBlocked as e:
        # Bloqué par un document : le passage a réussi, mais il faut valider
        stats.update(ok=True, erreur=None, bloque=str(e), duree=round(time.monotonic() - debut))
        save_and_push_status(stats)
        return 0
    except Exception as e:
        log.error("%s", expliquer(e))
        log.info("Détail technique : %s: %s", type(e).__name__, e)
        stats.update(ok=False, erreur=expliquer(e), duree=round(time.monotonic() - debut))
        save_and_push_status(stats)
        return 1

    log.info("%d jours extraits du planning.", len(new_planning))

    stats["bloque"] = None
    stats["jours"] = len(new_planning)
    stats["publies"] = sum(
        1 for v in new_planning.values()
        if not is_unavailable(v) and v.strip().upper() != "OFF"
    )

    old_planning = charger_etat()
    if old_planning is None:
        log.info("Première exécution : planning sauvegardé comme référence.")
        changed_dates = list(new_planning.keys())  # sync GCal complète
    else:
        changes = compare(old_planning, new_planning)
        changed_dates = [c[0] for c in changes]
        if changes:
            log.info("%d changement(s) : %s", len(changes), [c[0] for c in changes])

            # Un nouveau planning qui tombe (souvent le vendredi) n'est pas une modification :
            # chacun son message, son email, et seules les vraies modifs comptent dans le statut.
            nouveaux = [c for c in changes if est_publication(c[1])]
            modifs = [c for c in changes if not est_publication(c[1])]

            if nouveaux and NOTIFY_NEW_WEEKS:
                notify_discord_embed(
                    build_embeds(nouveaux, titre="🆕 Nouveau planning publié", quoi="jour(s) publié(s)"),
                    webhook=DISCORD_NEWPLANNING_WEBHOOK_URL,
                )
                notify_email(
                    "🆕 Nouveau planning publié",
                    build_email_body(nouveaux, "jour(s) publie(s)."),
                    html=build_email_html(nouveaux, titre="Nouveau planning publié", quoi="jour(s) publié(s)"),
                )
            if modifs:
                urgents = any(describe_change(*c)["color"] == COLOR_URGENT for c in modifs)
                do_ping = bool(DISCORD_PING) and (urgents or not DISCORD_PING_URGENT_ONLY)
                notify_discord_embed(build_embeds(modifs), ping=do_ping)
                notify_email(
                    "🚨 Planning modifié — à vérifier" if urgents else "📋 Ton planning a changé",
                    build_email_body(modifs),
                    html=build_email_html(modifs, titre="Planning modifié" if urgents else "Ton planning a changé"),
                )
                stats["derniere_modif"] = f"{len(modifs)} le {datetime.now().strftime('%d/%m à %Hh%M')}"
            if nouveaux:
                stats["derniere_publication"] = (
                    f"{nouveaux[0][0][:5]} au {nouveaux[-1][0][:5]}, le {datetime.now().strftime('%d/%m à %Hh%M')}"
                )
            log_retro_changes(changes)
            log_all_changes(changes)  # historique complet (dashboard)
        else:
            log.info("Aucun changement.")

    # L'état est enregistré avant l'agenda : si Google traîne, on ne renotifie pas tout.
    stockage.ecrire_json(STATE_FILE.name, new_planning)
    try:
        import contexte
        contexte.archiver(new_planning)
    except Exception as e:
        log.error("Archive du planning non mise à jour : %s", e)

    attente = stockage.lire_json(AGENDA_ATTENTE_FILE, []) or []
    a_synchroniser = list(dict.fromkeys(attente + changed_dates))
    if a_synchroniser:
        rates = gcal_sync(a_synchroniser, new_planning)
        if rates != attente:
            stockage.ecrire_json(AGENDA_ATTENTE_FILE, rates)

    entretien_paie(session)
    surveiller_disque()

    stats.update(ok=True, erreur=None, duree=round(time.monotonic() - debut))
    save_and_push_status(stats)
    log.info("Passage terminé en %d s.", stats["duree"])
    mise_a_jour_auto()
    return 0


def mise_a_jour_auto() -> None:
    """Cherche une nouvelle version, et l'installe si le réglage est activé."""
    try:
        import versions
        info = versions.verifier()
        if info.get("disponible") and reglages.valeurs()["MAJ_AUTO"]:
            log.info("Nouvelle version : installation automatique.")
            versions.installer()
    except Exception as e:
        log.warning("Vérification des mises à jour impossible : %s", e)


def save_and_push_status(stats: dict) -> None:
    """Sauvegarde les stats et met à jour le message Discord."""
    try:
        stockage.ecrire_json(STATUS_STATS_FILE.name, stats)
    except Exception as e:
        log.error("Sauvegarde stats échouée : %s", e)
    update_status(stats)


def tester(quoi: str) -> int:
    """Vérifie une connexion et l'explique en clair (installateur et dashboard)."""
    try:
        if quoi == "site":
            s = requests.Session()
            s.headers.update(HEADERS)
            detecter_url_active(s)
            login(s)
            print("OK Connexion au site réussie.")
            if PLANNING_PAGE:
                html = s.get(urljoin(BASE_URL + "/", PLANNING_PAGE.lstrip("/")), timeout=30).text
                if find_interstitial(html):
                    print("OK Connecté. Un document attend ta validation sur le site : lis-le pour débloquer ton planning.")
                    return 0
                n = len(DATE_RE.findall(html))
                print(f"OK Page du planning trouvée ({n} dates)." if n >= 5 else
                      "ERREUR Connecté, mais il n'y a pas de planning à cette adresse.")
                return 0 if n >= 5 else 1
            return 0
        if quoi == "discord":
            if not DISCORD_WEBHOOK_URL:
                print("ERREUR Aucun webhook Discord dans le .env.")
                return 1
            requests.post(DISCORD_WEBHOOK_URL, timeout=20, json={
                "content": "✅ planning-watch est bien relié à ce salon."}).raise_for_status()
            print("OK Message envoyé sur Discord.")
            return 0
        if quoi == "email":
            if not (SMTP_USER and SMTP_PASSWORD and EMAIL_TO):
                print("ERREUR L'email n'est pas configuré dans le .env.")
                return 1
            msg = MIMEText("planning-watch sait t'écrire : tu recevras ici les changements de planning.", "plain", "utf-8")
            msg["Subject"], msg["From"], msg["To"] = "✅ Essai planning-watch", SMTP_USER, EMAIL_TO
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as serveur:
                serveur.starttls()
                serveur.login(SMTP_USER, SMTP_PASSWORD)
                serveur.send_message(msg)
            print("OK Email envoyé.")
            return 0
        if quoi == "agenda":
            if not GCAL_ENABLED:
                print("ERREUR La synchro agenda est désactivée.")
                return 1
            service = gcal_service()
            nom = service.calendars().get(calendarId=GCAL_CALENDAR_ID).execute().get("summary", "")
            print(f"OK Agenda « {nom} » accessible.")
            return 0
    except Exception as e:
        if quoi == "site":
            print("ERREUR " + expliquer(e))
        elif isinstance(e, smtplib.SMTPAuthenticationError):
            print("ERREUR Mot de passe refusé. Avec Gmail, il faut un mot de passe d'application, pas le tien.")
        elif isinstance(e, requests.HTTPError):
            print("ERREUR Discord refuse ce webhook : il a sûrement été supprimé, recrée-le.")
        else:
            print("ERREUR " + re.sub(r"https?://\S+", "[adresse]", stockage.masquer_webhooks(str(e)))[:200])
        return 1
    print("ERREUR Test inconnu : site, discord, email ou agenda.")
    return 1


def autoriser_google() -> int:
    """Lance le flux OAuth une fois pour générer token.json."""
    print("=== Autorisation Google Agenda ===")
    print("Une URL va s'afficher. Ouvre-la sur ton PC (avec le tunnel SSH),")
    print("connecte-toi à ton Gmail et autorise l'accès.\n")
    try:
        service = gcal_service(interactif=True)
        cals = service.calendarList().list().execute().get("items", [])
        print("\n✅ Autorisation réussie ! Jeton enregistré :", GCAL_OAUTH_TOKEN_FILE)
        print(f"\n{len(cals)} agenda(s) accessible(s) :")
        for c in cals:
            print(f"   • {c.get('summary')}  →  ID: {c.get('id')}")
        print("\nCopie l'ID de ton agenda 'Travail' dans GCAL_CALENDAR_ID du .env.")
        return 0
    except Exception as e:
        print("\n❌ Échec :", e)
        return 1


if __name__ == "__main__":
    if "--autoriser-google" in sys.argv:
        sys.exit(autoriser_google())
    if "--test" in sys.argv:
        sys.exit(tester(sys.argv[-1]))
    sys.exit(main())