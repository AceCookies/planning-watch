#!/usr/bin/env python3
"""
serve_dashboard.py — Le serveur web du dashboard.

Lancé en permanence par systemd. Réglages lus dans le .env :
  DASHBOARD_USER, DASHBOARD_PASSWORD   identifiants de connexion (obligatoires)
  DASHBOARD_PORT                       port (8080 par défaut)
  DASHBOARD_ADRESSE                    127.0.0.1 = joignable seulement à travers un serveur web en https
  DASHBOARD_CERT, DASHBOARD_KEY        certificat HTTPS (facultatif)

    python serve_dashboard.py              démarre le serveur
    python serve_dashboard.py --verifier   contrôle que tout se charge, sans démarrer
    python serve_dashboard.py --demo       essaie le dashboard avec des données inventées

Le dashboard n'affiche et n'accepte JAMAIS de mot de passe, de webhook ou de
jeton : ceux-là restent dans le .env, sur le serveur.
"""

import base64
import gzip
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

DEMO = "--demo" in sys.argv
if DEMO:
    os.environ["PW_DONNEES"] = tempfile.mkdtemp(prefix="planning-watch-demo-")

from dotenv import load_dotenv  # noqa: E402

import stockage  # noqa: E402

if DEMO:
    import demo  # noqa: E402
    demo.preparer()

import agenda_ics  # noqa: E402
import contexte  # noqa: E402
import dashboard  # noqa: E402
import reglages  # noqa: E402
import versions  # noqa: E402

RACINE = stockage.RACINE
ENV = stockage.DONNEES / ".env"
STATIQUE = RACINE / "static"
SESSION_JOURS = 60
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".webmanifest": "application/manifest+json", ".txt": "text/plain; charset=utf-8"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; "
       "frame-ancestors 'none'")
MDP_INTERDITS = {"", "choisis_un_mot_de_passe_solide", "choisis_un_mot_de_passe", "admin", "password", "motdepasse"}

DEMARRAGE = secrets.token_hex(6)        # change à chaque redémarrage : le navigateur sait quand se recharger
_env_vu = None


def charger_env() -> None:
    """Relit le .env s'il a changé : pas besoin de redémarrer après une modification."""
    global _env_vu
    try:
        t = ENV.stat().st_mtime
    except OSError:
        return
    if t != _env_vu:
        load_dotenv(ENV, override=_env_vu is not None)
        _env_vu = t


def identifiants() -> tuple:
    charger_env()
    return os.getenv("DASHBOARD_USER") or "admin", os.getenv("DASHBOARD_PASSWORD") or ""


# ---------------------------------------------------------------------------
# Connexion : jeton signé dans un cookie, valable 60 jours
# ---------------------------------------------------------------------------

def _secret() -> bytes:
    f = stockage.chemin(".secret_dashboard")
    try:
        s = f.read_bytes()
        if len(s) >= 32:
            return s
    except OSError:
        pass
    s = secrets.token_bytes(48)
    stockage.ecrire_octets(f, s)
    return s


SECRET = _secret()


def _signature(corps: str) -> str:
    # Le mot de passe entre dans la clé : le changer déconnecte tous les appareils.
    cle = hashlib.sha256(SECRET + "\0".join(identifiants()).encode()).digest()
    return base64.urlsafe_b64encode(hmac.new(cle, corps.encode(), hashlib.sha256).digest()).decode().rstrip("=")


def nouveau_jeton() -> str:
    corps = f"{int(time.time()) + SESSION_JOURS * 86400}.{secrets.token_urlsafe(9)}"
    return f"{corps}.{_signature(corps)}"


def jeton_valide(jeton: str) -> bool:
    try:
        fin, alea, sig = jeton.split(".")
        return hmac.compare_digest(sig, _signature(f"{fin}.{alea}")) and int(fin) > time.time()
    except (ValueError, AttributeError):
        return False


class Freins:
    """Bloque les essais de mots de passe en rafale."""

    ESSAIS, FENETRE, GLOBAL = 6, 900, 60

    def __init__(self):
        self.rates = defaultdict(list)
        self.verrou = threading.Lock()

    def attente(self, ip: str) -> int:
        """Secondes à patienter avant un nouvel essai (0 = autorisé)."""
        t = time.time()
        with self.verrou:
            for k in list(self.rates):
                self.rates[k] = [x for x in self.rates[k] if t - x < self.FENETRE]
                if not self.rates[k]:
                    del self.rates[k]
            ici = self.rates.get(ip, [])
            if len(ici) >= self.ESSAIS:
                return int(self.FENETRE - (t - ici[-self.ESSAIS])) + 1
            tous = sorted(x for v in self.rates.values() for x in v)
            if len(tous) >= self.GLOBAL:
                return int(self.FENETRE - (t - tous[-self.GLOBAL])) + 1
        return 0

    def rate(self, ip: str) -> None:
        with self.verrou:
            self.rates[ip].append(time.time())

    def ok(self, ip: str) -> None:
        with self.verrou:
            self.rates.pop(ip, None)


FREINS = Freins()


# ---------------------------------------------------------------------------
# Tâches lancées depuis le dashboard (une seule à la fois)
# ---------------------------------------------------------------------------

class Tache:
    COMMANDES = {"synchro": ["planning_watch.py"], "releves": ["maj_releves.py"]}

    def __init__(self):
        self.verrou = threading.Lock()
        self.nom, self.etat, self.lignes, self.debut, self.fin = None, None, [], None, None

    def resume(self) -> dict:
        d = {"nom": self.nom, "etat": self.etat, "lignes": self.lignes[-14:], "debut": self.debut, "fin": self.fin}
        if self.nom == "maj":
            try:
                txt = stockage.chemin(versions.JOURNAL).read_text(encoding="utf-8", errors="replace")
                d["lignes"] = [dashboard.nettoyer(l) for l in txt.splitlines() if l.strip()][-14:]
                if "[FIN]" in txt:
                    d["etat"] = "ok" if "[FIN] ok" in txt else "erreur"
                    d["lignes"] = [l for l in d["lignes"] if not l.startswith("[FIN]")]
            except OSError:
                pass
        return d

    def lancer(self, nom: str) -> bool:
        with self.verrou:
            if self.etat == "en_cours" and not (self.nom == "maj" and time.time() - self.debut > 600):
                return False
            self.nom, self.etat, self.lignes, self.debut, self.fin = nom, "en_cours", [], time.time(), None
        if nom == "maj":
            versions.installer()
        else:
            threading.Thread(target=self._suivre, args=(nom,), daemon=True).start()
        return True

    def _suivre(self, nom: str) -> None:
        code = 1
        try:
            p = subprocess.Popen([sys.executable, *self.COMMANDES[nom]], cwd=str(RACINE), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
            garde = threading.Timer(600, p.kill)
            garde.start()
            for l in p.stdout:
                l = re.sub(r"^\d{4}-\d{2}-\d{2} [\d:,]+ \[(\w+)\] ", lambda m: "" if m[1] == "INFO" else f"{m[1]} : ", l.strip())
                if l:
                    self.lignes.append(dashboard.nettoyer(l)[:240])
            code = p.wait()
            garde.cancel()
        except OSError as e:
            self.lignes.append(f"Impossible de lancer la tâche : {e.strerror}")
        self.fin = time.time()
        self.etat = {0: "ok", 3: "occupe"}.get(code, "erreur")


TACHE = Tache()


def lancer_test(quoi: str) -> tuple:
    """(réussi, message) pour les boutons « Tester »."""
    try:
        r = subprocess.run([sys.executable, "planning_watch.py", "--test", quoi], cwd=str(RACINE),
                           capture_output=True, text=True, timeout=75, stdin=subprocess.DEVNULL)
        lignes = [l for l in r.stdout.splitlines() if l.startswith(("OK ", "ERREUR "))]
        txt = lignes[-1] if lignes else "ERREUR Le test n'a rien répondu."
        return r.returncode == 0, dashboard.nettoyer(txt.split(" ", 1)[1])
    except subprocess.TimeoutExpired:
        return False, "Pas de réponse au bout d'une minute."


def _limites():
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (40, 40))
    resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000))


def importer_bulletin(octets: bytes) -> tuple:
    """Lit un PDF reçu dans un processus à part, bridé, puis l'efface. Renvoie (ok, message)."""
    fd, tmp = tempfile.mkstemp(prefix=".import-", suffix=".pdf", dir=str(stockage.DONNEES))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(octets)
        r = subprocess.run([sys.executable, "bulletins.py", "--importer", tmp], cwd=str(RACINE),
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, preexec_fn=_limites)
        ligne = (r.stdout.strip().splitlines() or [""])[-1]
        if r.returncode == 0 and ligne.startswith("OK "):
            return True, ligne[3:]
        return False, ligne[7:] if ligne.startswith("ERREUR ") else "Ce PDF n'a pas pu être lu."
    except subprocess.TimeoutExpired:
        return False, "Ce PDF est trop long à lire."
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Fichiers de l'interface, chargés une fois pour toutes
# ---------------------------------------------------------------------------

def _charger_statiques() -> dict:
    out = {}
    for f in STATIQUE.rglob("*"):
        if f.is_file() and f.suffix in TYPES:
            o = f.read_bytes()
            texte = f.suffix in (".html", ".css", ".js", ".svg", ".webmanifest", ".txt")
            out["/" + f.relative_to(STATIQUE).as_posix()] = {
                "type": TYPES[f.suffix], "brut": o, "gz": gzip.compress(o, 6) if texte else None,
                "etag": '"' + hashlib.sha256(o).hexdigest()[:20] + '"'}
    return out


FICHIERS = _charger_statiques()
PAGES_PUBLIQUES = {"/connexion.html"}


class Erreur(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "planning-watch", ""
    timeout = 20            # une connexion muette est coupée au lieu de bloquer

    # --- petits outils -------------------------------------------------------

    def log_message(self, *a):
        pass

    def ip(self) -> str:
        ip = self.client_address[0]
        if ip in ("127.0.0.1", "::1") and self.headers.get("X-Forwarded-For"):
            return self.headers["X-Forwarded-For"].split(",")[-1].strip()[:60]
        return ip

    def chiffre(self) -> bool:
        """La liaison est-elle protégée (HTTPS, tunnel ou réseau local) ?"""
        if self.server.tls:
            return True
        ip = ipaddress.ip_address(self.client_address[0].split("%")[0])
        if ip.is_loopback:          # tunnel SSH, ou serveur web placé devant
            proto = self.headers.get("X-Forwarded-Proto")
            return proto == "https" if proto else not self.headers.get("X-Forwarded-For")
        ip = getattr(ip, "ipv4_mapped", None) or ip
        return ip.is_private

    def connecte(self) -> bool:
        if DEMO:
            return True
        m = re.search(r"(?:^|;\s*)pw_session=([\w.\-]+)", self.headers.get("Cookie", ""))
        return bool(m) and jeton_valide(m[1])

    def envoyer(self, code: int, type_: str, corps: bytes, entetes: dict = None):
        self.send_response(code)
        for k, v in {"Content-Type": type_, "Content-Length": str(len(corps)), "X-Content-Type-Options": "nosniff",
                     "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY", "Content-Security-Policy": CSP,
                     "Cache-Control": "no-store", **(entetes or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and code != 304:
            self.wfile.write(corps)

    def json(self, objet, code: int = 200, entetes: dict = None):
        o = json.dumps(objet, ensure_ascii=False, separators=(",", ":")).encode()
        e = dict(entetes or {})
        if len(o) > 1200 and "gzip" in self.headers.get("Accept-Encoding", ""):
            o = gzip.compress(o, 5)
            e["Content-Encoding"] = "gzip"
        self.envoyer(code, "application/json; charset=utf-8", o, e)

    def rediriger(self, ou: str):
        self.envoyer(303, "text/plain; charset=utf-8", b"", {"Location": ou})

    def fichier(self, nom: str):
        f = FICHIERS.get(nom)
        if not f:
            raise Erreur(404, "Page introuvable.")
        e = {"ETag": f["etag"], "Cache-Control": "no-cache"}
        if self.headers.get("If-None-Match") == f["etag"]:
            return self.envoyer(304, f["type"], b"", e)
        if f["gz"] and "gzip" in self.headers.get("Accept-Encoding", ""):
            return self.envoyer(200, f["type"], f["gz"], {**e, "Content-Encoding": "gzip"})
        return self.envoyer(200, f["type"], f["brut"], e)

    def corps(self, maxi: int) -> bytes:
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Erreur(411, "Taille manquante.") from None
        if n < 0 or n > maxi:
            self.close_connection = True
            raise Erreur(413, "Envoi trop gros.")
        return self.rfile.read(n)

    def corps_json(self) -> dict:
        if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
            raise Erreur(415, "Format inattendu.")
        try:
            d = json.loads(self._corps or b"{}")
        except ValueError:
            raise Erreur(400, "Données illisibles.") from None
        if not isinstance(d, dict):
            raise Erreur(400, "Données illisibles.")
        return d

    def meme_origine(self) -> bool:
        """Refuse les envois déclenchés depuis un autre site."""
        if self.headers.get("X-Planning-Watch") != "1":
            return False
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return False
        o = self.headers.get("Origin")
        return not o or urlsplit(o).netloc == self.headers.get("Host")

    # --- aiguillage ----------------------------------------------------------

    def _traiter(self, f):
        try:
            charger_env()
            f()
        except Erreur as e:
            fin = {}
            if self.command == "POST":          # le corps n'a peut-être pas été lu : on ne réutilise pas la connexion
                self.close_connection = True
                fin = {"Connection": "close"}
            try:
                self.json({"erreur": e.message}, e.code, fin)
            except OSError:
                pass
        except (OSError, ssl.SSLError):
            self.close_connection = True        # le navigateur est parti : rien à faire
        except Exception as e:                  # noqa: BLE001 — un bug ne doit pas couper le service
            print(f"Erreur sur {self.path.split('?')[0]} : {type(e).__name__}: {e}", flush=True)
            try:
                self.json({"erreur": "Le serveur a rencontré un souci. Détail dans son journal."}, 500)
            except OSError:
                pass

    def do_GET(self):
        self._traiter(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self._traiter(self.post)

    def get(self):
        p = unquote(self.path.split("?")[0])
        if p == "/connexion":
            return self.rediriger("/") if self.connecte() else self.fichier("/connexion.html")
        if p.startswith("/static/") and p != "/static/index.html":
            return self.fichier(p[7:])
        if p in ("/favicon.ico", "/apple-touch-icon.png"):
            return self.fichier("/icone-180.png")
        m = re.fullmatch(r"/agenda/([\w-]{24,64})\.ics", p)
        if m:                       # lu par l'agenda du téléphone, qui ne sait pas se connecter : l'adresse est le secret
            j = agenda_ics.jeton()
            if not j or not hmac.compare_digest(j.encode(), m[1].encode()):
                raise Erreur(404, "Page introuvable.")
            return self.envoyer(200, "text/calendar; charset=utf-8",
                                agenda_ics.generer(contexte.Contexte(), dashboard.categorie, dashboard.CODES),
                                {"Content-Disposition": 'inline; filename="planning.ics"', "Cache-Control": "private, max-age=600"})
        if not self.connecte():
            if p.startswith("/api/"):
                raise Erreur(401, "Reconnecte-toi.")
            return self.rediriger("/connexion")
        if p == "/":
            return self.fichier("/index.html")
        if p == "/api/etat":
            return self.json(self.etat())
        if p == "/api/tache":
            return self.json({**TACHE.resume(), "demarrage": DEMARRAGE})
        m = re.fullmatch(r"/api/note/([0-9-]{8,40}\.pdf)", p)
        if m:
            f = stockage.chemin("notes_pdf") / m[1]
            if not f.is_file():
                raise Erreur(404, "Ce PDF n'est plus sur le serveur.")
            return self.envoyer(200, "application/pdf", f.read_bytes(),
                                {"Content-Disposition": f'inline; filename="{m[1]}"', "Cache-Control": "private, max-age=3600",
                                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; object-src 'self'"})
        raise Erreur(404, "Page introuvable.")

    def etat(self) -> dict:
        d = dashboard.construire(demo.AUJOURDHUI if DEMO else None)
        d["serveur"] = {"chiffre": self.chiffre(), "demo": DEMO, "tache": TACHE.resume(), "demarrage": DEMARRAGE}
        if DEMO:
            demo.maquiller(d)
        return d

    def post(self):
        p = self.path.split("?")[0]
        if not self.meme_origine():
            raise Erreur(403, "Envoi refusé : il ne vient pas du dashboard.")
        if p != "/api/bulletin":        # toujours lire le corps, sinon il se colle à la requête suivante
            self._corps = self.corps(16_384)
        if p == "/api/connexion":
            return self.connexion()
        if not self.connecte():
            raise Erreur(401, "Reconnecte-toi.")
        if p == "/api/deconnexion":
            return self.json({"ok": True}, entetes={"Set-Cookie": "pw_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
        if p == "/api/reglages":
            d = self.corps_json()
            try:
                if "supprimer" in d:
                    reglages.supprimer_periode(str(d["supprimer"]))
                else:
                    reglages.enregistrer(d.get("valeurs"), d.get("depuis"))
            except reglages.ReglageInvalide as e:
                raise Erreur(422, str(e)) from None
            return self.json(self.etat())
        if DEMO:
            raise Erreur(409, "C'est une démo : cette action est désactivée.")
        if p == "/api/tache":
            nom = self.corps_json().get("nom")
            if nom not in ("synchro", "releves", "maj"):
                raise Erreur(400, "Tâche inconnue.")
            if not TACHE.lancer(nom):
                raise Erreur(409, "Une tâche est déjà en cours, attends qu'elle finisse.")
            return self.json(TACHE.resume())
        if p == "/api/version":
            return self.json(versions.verifier(force=True))
        if p == "/api/test":
            quoi = self.corps_json().get("quoi")
            if quoi not in ("site", "discord", "email", "agenda"):
                raise Erreur(400, "Test inconnu.")
            ok, msg = lancer_test(quoi)
            return self.json({"ok": ok, "message": msg})
        if p == "/api/agenda":
            {"creer": agenda_ics.creer, "supprimer": agenda_ics.supprimer}.get(
                str(self.corps_json().get("action")), lambda: None)()
            return self.json(self.etat())
        if p == "/api/bulletin":
            if not self.chiffre():
                self.close_connection = True
                raise Erreur(403, "Envoi bloqué : la connexion n'est pas en HTTPS, ton bulletin circulerait en clair.")
            import bulletins
            o = self.corps(bulletins.TAILLE_MAX)
            if not o.startswith(b"%PDF"):
                raise Erreur(415, "Ce fichier n'est pas un PDF.")
            ok, msg = importer_bulletin(o)
            if not ok:
                raise Erreur(422, msg)
            return self.json({"mois": msg, "etat": self.etat()})
        raise Erreur(404, "Page introuvable.")

    def connexion(self):
        ip = self.ip()
        attente = FREINS.attente(ip)
        if attente:
            raise Erreur(429, f"Trop d'essais. Réessaie dans {max(1, round(attente / 60))} min.")
        d = self.corps_json()
        u, mdp = identifiants()
        bon = hmac.compare_digest(str(d.get("utilisateur", "")).encode(), u.encode())
        bon &= hmac.compare_digest(str(d.get("motdepasse", "")).encode(), mdp.encode())
        if not bon or mdp in MDP_INTERDITS:
            FREINS.rate(ip)
            time.sleep(0.6)
            print(f"Connexion refusée depuis {ip}", flush=True)
            raise Erreur(401, "Identifiant ou mot de passe incorrect.")
        FREINS.ok(ip)
        securise = "; Secure" if self.server.tls or self.headers.get("X-Forwarded-Proto") == "https" else ""
        self.json({"ok": True}, entetes={"Set-Cookie": f"pw_session={nouveau_jeton()}; Path=/; HttpOnly; SameSite=Strict; "
                                                       f"Max-Age={SESSION_JOURS * 86400}{securise}"})


class Serveur(ThreadingHTTPServer):
    """Un fil par connexion, avec un plafond : aucune connexion lente ne bloque les autres."""

    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64
    PLACES = 80

    def __init__(self, adresse, contexte_tls=None):
        super().__init__(adresse, Handler)
        self.tls = contexte_tls
        self.places = threading.BoundedSemaphore(self.PLACES)

    def process_request(self, requete, client):
        if not self.places.acquire(blocking=False):
            self.shutdown_request(requete)
            return
        try:
            super().process_request(requete, client)
        except BaseException:
            self.places.release()
            raise

    def process_request_thread(self, requete, client):
        try:
            if self.tls:
                requete.settimeout(15)
                try:            # la poignée de main TLS se fait ici, jamais dans la boucle d'accueil
                    requete = self.tls.wrap_socket(requete, server_side=True)
                except (OSError, ssl.SSLError):
                    self.shutdown_request(requete)
                    return
            super().process_request_thread(requete, client)
        finally:
            self.places.release()

    def handle_error(self, requete, client):
        pass


def _tls():
    cert, cle = os.getenv("DASHBOARD_CERT"), os.getenv("DASHBOARD_KEY")
    if not (cert and cle):
        return None
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(cert, cle)
    return ctx


def main() -> int:
    charger_env()
    manquants = [n for n in ("/index.html", "/connexion.html", "/app.js", "/app.css") if n not in FICHIERS]
    if manquants:
        print("Fichiers manquants dans static/ :", ", ".join(manquants))
        return 1
    if "--verifier" in sys.argv:
        dashboard.construire()
        import bulletins, maj_releves, planning_watch  # noqa: F401,E401 — on veut juste qu'ils se chargent
        if (stockage.DONNEES / ".env").exists() and identifiants()[1] in MDP_INTERDITS:
            print("Choisis un vrai mot de passe pour le dashboard : ligne DASHBOARD_PASSWORD du fichier .env.")
            return 1
        print(f"OK version {versions.locale()}")
        return 0
    if DEMO:
        port = int(os.getenv("DASHBOARD_PORT_DEMO", "8099"))
        print(f"Démo : ouvre http://localhost:{port} (données inventées, Ctrl+C pour arrêter)", flush=True)
        Serveur(("127.0.0.1", port)).serve_forever()
        return 0
    if identifiants()[1] in MDP_INTERDITS:
        print("Le dashboard ne démarre pas sans vrai mot de passe : ligne DASHBOARD_PASSWORD du fichier .env.")
        return 1
    port = int(os.getenv("DASHBOARD_PORT", "8080"))
    tls = _tls()
    print(f"Dashboard en ligne sur le port {port} ({'https' if tls else 'http'})", flush=True)
    Serveur((os.getenv("DASHBOARD_ADRESSE") or "0.0.0.0", port), tls).serve_forever()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        pass
