#!/bin/bash
# installer.sh — installe planning-watch en posant quelques questions.
#
#     bash installer.sh
#
# Tu peux le relancer quand tu veux : il garde ce qui est déjà configuré.

V='\033[1;35m'; OK='\033[1;32m'; NON='\033[1;31m'; GRIS='\033[0;90m'; Z='\033[0m'
titre() { echo; echo -e "${V}$1${Z}"; }
bien()  { echo -e "  ${OK}✓${Z} $1"; }
rate()  { echo -e "  ${NON}✗${Z} $1"; }
note()  { echo -e "  ${GRIS}$1${Z}"; }

interrompu() {
    echo; rate "Installation interrompue. Relance « bash installer.sh » quand tu veux : ce qui est fait reste fait."
    exit 1
}
trap interrompu INT

# demander VARIABLE "question"          la réponse s'affiche
# demander_secret VARIABLE "question"   la réponse ne s'affiche pas
demander() {
    local reponse=""
    read -rp "  $2" reponse || [ -n "$reponse" ] || interrompu
    reponse="${reponse#"${reponse%%[![:space:]]*}"}"; reponse="${reponse%"${reponse##*[![:space:]]}"}"
    printf -v "$1" '%s' "$reponse"
}
demander_secret() {
    local reponse=""
    read -rsp "  $2" reponse || [ -n "$reponse" ] || interrompu
    echo
    printf -v "$1" '%s' "$reponse"
}

# Lire et écrire une valeur du .env sans rien casser autour
lire() { ./venv/bin/python - "$1" <<'PY'
import sys
from dotenv import dotenv_values
print(dotenv_values(".env", interpolate=False).get(sys.argv[1]) or "", end="")
PY
}
ecrire() { CLE="$1" VAL="$2" ./venv/bin/python - <<'PY'
import os
from dotenv import set_key
set_key(".env", os.environ["CLE"], os.environ["VAL"], quote_mode="auto")
os.chmod(".env", 0o600)
PY
}

# Essaie une connexion : la réponse est dans $REP, sans « OK » ni « ERREUR »
essai() {
    REP=$(./venv/bin/python planning_watch.py --test "$1" 2>/dev/null </dev/null | grep -E '^(OK|ERREUR) ' | tail -1)
    case "$REP" in
        "OK "*)     REP="${REP#OK }";     return 0 ;;
        "ERREUR "*) REP="${REP#ERREUR }"; REP="${REP%% Si tu l*}"; REP="${REP%% Relance*}"; return 1 ;;
        *)          REP="Le programme n'a rien répondu."; return 1 ;;
    esac
}

port_libre() { ./venv/bin/python - "$1" <<'PY'
import socket, sys
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
try:
    s.bind(("0.0.0.0", int(sys.argv[1])))
except OSError:
    sys.exit(1)
PY
}

installer() {
    cd "$(dirname "$(readlink -f "$0")")" || exit 1
    DOSSIER=$(pwd)
    SUDO=""
    [ "$(id -u)" -ne 0 ] && SUDO="sudo"

    echo -e "${V}planning-watch${Z} : installation. Compte 5 minutes."
    note "Pour passer une étape facultative, appuie juste sur Entrée."

    # ------------------------------------------------------------------
    titre "1/6  Préparation du serveur"
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || ! python3 -c 'import venv, ensurepip' 2>/dev/null \
        || ! command -v crontab >/dev/null || ! command -v git >/dev/null; then
        if command -v apt-get >/dev/null; then
            note "J'installe Python, git et cron…"
            { $SUDO apt-get update -qq && $SUDO DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 python3-venv git cron; } \
                </dev/null >/dev/null 2>&1
        fi
    fi
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null || { rate "Il faut Python 3.10 ou plus récent."; exit 1; }
    if command -v timedatectl >/dev/null && [ "$(timedatectl show -p Timezone --value 2>/dev/null)" != "Europe/Paris" ]; then
        $SUDO timedatectl set-timezone Europe/Paris </dev/null 2>/dev/null && bien "Heure du serveur réglée sur Paris"
    fi
    [ -x venv/bin/python ] || python3 -m venv venv </dev/null || { rate "Impossible de créer l'environnement Python."; exit 1; }
    note "J'installe le programme, ça prend une minute…"
    ./venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt </dev/null \
        || { rate "L'installation a échoué. Vérifie la connexion internet du serveur, puis relance."; exit 1; }
    [ -f .env ] || cp .env.example .env
    chmod 600 .env
    mkdir -p bulletins && chmod 700 bulletins       # pour y déposer ses bulletins de paie en PDF
    bien "Programme prêt"

    # ------------------------------------------------------------------
    titre "2/6  Ton site du personnel"
    local fait=non url="" base login mdp r deja
    deja=$(lire SITE_LOGIN)
    if [ -n "$deja" ] && [ "$deja" != "ton_identifiant" ] && [ -n "$(lire PLANNING_PAGE)" ]; then
        demander r "Garder l'identifiant déjà enregistré ($deja) ? [O/n] "
        if [[ ! "$r" =~ ^[nN] ]]; then
            if essai site; then bien "$REP"; fait=oui; else rate "$REP"; fi
        fi
    fi
    while [ $fait = non ]; do
        if [ -z "$url" ]; then
            note "Ouvre ton planning dans ton navigateur, puis copie l'adresse de la page."
            demander url "Adresse de la page de ton planning : "
            if [[ ! "$url" =~ ^https?://[^/]+/.+ ]]; then
                rate "Il me faut l'adresse complète de la page, qui commence par https://"
                url=""; continue
            fi
            base=$(sed -E 's#^(https?://[^/]+).*#\1#' <<<"$url")
            ecrire SITE_URL "$base"
            ecrire PLANNING_PAGE "${url#"$base"}"
            ecrire LOGIN_PAGE "/"
        fi
        demander login "Ton identifiant sur ce site : "
        demander_secret mdp "Ton mot de passe (rien ne s'affiche, c'est normal) : "
        ecrire SITE_LOGIN "$login"
        ecrire SITE_PASSWORD "$mdp"
        note "J'essaie de me connecter…"
        if essai site; then bien "$REP"; break; fi
        rate "$REP"
        demander r "Recommencer ? [O/n] "
        [[ "$r" =~ ^[nN] ]] && break
        # Mauvais mot de passe : l'adresse est bonne, on ne la redemande pas
        [[ "$REP" == *"mot de passe"* ]] || url=""
    done

    # ------------------------------------------------------------------
    titre "3/6  Alertes Discord (facultatif)"
    local w
    if [ -n "$(lire DISCORD_WEBHOOK_URL)" ]; then bien "Déjà relié"; else
        note "Dans Discord : ton salon, Modifier le salon, Intégrations, Webhooks, Nouveau webhook, Copier l'URL."
        while true; do
            demander w "URL du webhook : "
            [ -z "$w" ] && break
            ecrire DISCORD_WEBHOOK_URL "$w"
            if essai discord; then bien "$REP Va voir ton salon."; break; fi
            rate "$REP"; ecrire DISCORD_WEBHOOK_URL ""
        done
    fi

    # ------------------------------------------------------------------
    titre "4/6  Alertes par email (facultatif)"
    local mail secret
    mail=$(lire EMAIL_TO)
    if [ -n "$mail" ] && [ "$mail" != "destinataire@exemple.fr" ]; then bien "Déjà configurées"; else
        note "Avec Gmail, il faut un mot de passe d'application : https://myaccount.google.com/apppasswords"
        while true; do
            demander mail "Ton adresse Gmail : "
            if [ -z "$mail" ]; then ecrire EMAIL_TO ""; break; fi
            demander_secret secret "Mot de passe d'application (16 lettres) : "
            ecrire SMTP_USER "$mail"; ecrire SMTP_PASSWORD "${secret// /}"; ecrire EMAIL_TO "$mail"
            if essai email; then bien "$REP"; break; fi
            rate "$REP"; ecrire EMAIL_TO ""
        done
    fi

    # ------------------------------------------------------------------
    titre "5/6  Ton dashboard"
    local p u port depart
    p=$(lire DASHBOARD_PASSWORD)
    if [ -n "$p" ] && [ "$p" != "choisis_un_mot_de_passe_solide" ]; then bien "Mot de passe déjà choisi"; else
        note "Invente un identifiant et un mot de passe, différents de ceux du site du personnel."
        demander u "Identifiant [admin] : "
        ecrire DASHBOARD_USER "${u:-admin}"
        while true; do
            demander_secret p "Mot de passe (8 caractères minimum) : "
            if [ "${#p}" -lt 8 ]; then rate "Trop court."; continue; fi
            demander_secret r "Encore une fois : "
            [ "$p" = "$r" ] && break
            rate "Les deux ne sont pas pareils, on recommence."
        done
        ecrire DASHBOARD_PASSWORD "$p"
        bien "C'est noté"
    fi
    port=$(lire DASHBOARD_PORT); port=${port:-8080}; depart=$port
    if ! systemctl is-active --quiet planning-dashboard 2>/dev/null; then
        while ! port_libre "$port" && [ "$port" -lt $((depart + 20)) ]; do port=$((port + 1)); done
        if [ "$port" != "$depart" ]; then
            ecrire DASHBOARD_PORT "$port"
            note "Le port $depart est déjà pris par un autre programme : je prends le $port."
        fi
    fi

    # ------------------------------------------------------------------
    titre "6/6  Démarrage automatique"
    local actuel ip
    if command -v crontab >/dev/null; then
        # On ajoute seulement notre ligne : les autres tâches du serveur ne bougent pas
        actuel=$(crontab -l 2>/dev/null)
        if grep -v '^#' <<<"$actuel" | grep -F "$DOSSIER" | grep -q "planning_watch.py"; then
            bien "Passages automatiques déjà programmés"
        else
            { [ -n "$actuel" ] && echo "$actuel"
              echo "0 8,12,17,21 * * * cd $DOSSIER && ./venv/bin/python planning_watch.py >> cron.log 2>&1"; } | crontab - \
                && bien "Un passage à 8 h, 12 h, 17 h et 21 h, tous les jours"
        fi
    else
        rate "cron n'est pas disponible : les passages ne seront pas automatiques."
    fi

    if command -v systemctl >/dev/null && [ -d /run/systemd/system ]; then
        sed -e "s#__DOSSIER__#$DOSSIER#g" -e "s#__UTILISATEUR__#$(id -un)#g" planning-dashboard.service \
            | $SUDO tee /etc/systemd/system/planning-dashboard.service >/dev/null
        $SUDO systemctl daemon-reload
        $SUDO systemctl enable --quiet planning-dashboard
        $SUDO systemctl restart planning-dashboard
        sleep 3
        if systemctl is-active --quiet planning-dashboard; then bien "Dashboard démarré, et relancé tout seul si le serveur redémarre"
        else rate "Le dashboard ne démarre pas. Pour voir pourquoi : journalctl -u planning-dashboard -n 20"; fi
        if command -v ufw >/dev/null && $SUDO ufw status 2>/dev/null | grep -q "Status: active"; then
            $SUDO ufw allow "$port"/tcp >/dev/null && bien "Port $port ouvert dans le pare-feu"
        fi
    else
        note "Pour ouvrir le dashboard : ./venv/bin/python serve_dashboard.py"
    fi

    note "Premier passage : je vais chercher ton planning…"
    if ./venv/bin/python planning_watch.py >/dev/null 2>&1 </dev/null; then bien "Planning récupéré"
    else rate "Le premier passage n'a pas marché. L'explication est dans le dashboard, page Synchro."; fi

    ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    if [ -z "$ip" ] || [[ "$ip" =~ ^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.) ]]; then
        ip=$(curl -s --max-time 5 https://api.ipify.org 2>/dev/null || echo "$ip")
    fi
    echo; echo -e "${OK}C'est prêt.${Z} Ouvre ${V}http://${ip:-adresse-de-ton-serveur}:$port${Z}"
    note "Commence par la page Réglages : choisis ton coefficient, le dashboard fait le reste."
}
installer "$@"
exit
