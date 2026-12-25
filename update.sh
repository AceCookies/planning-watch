#!/bin/bash
# update.sh — met planning-watch à jour depuis GitHub.
#
#     bash update.sh
#
# Tes données et tes réglages ne bougent pas. Si la nouvelle version ne
# démarre pas, l'ancienne est remise en place toute seule.

maj() {
    cd "$(dirname "$(readlink -f "$0")")" || exit 1
    PY=./venv/bin/python
    [ -x "$PY" ] || PY=python3

    exec 9>.verrou-maj
    if ! flock -n 9; then echo "Une mise à jour est déjà en cours."; echo "[FIN] erreur"; exit 1; fi

    echec() { echo "$1"; echo "[FIN] erreur"; exit 1; }

    [ -d .git ] || echec "Cette installation ne vient pas de GitHub : refais une installation avec le README."
    echo "Recherche d'une nouvelle version…"
    GIT_TERMINAL_PROMPT=0 git fetch --quiet origin main || echec "GitHub ne répond pas. Réessaie plus tard."

    AVANT=$(git rev-parse HEAD)
    if [ -z "$(git rev-list HEAD..origin/main)" ]; then
        echo "Tu as déjà la dernière version ($(cat VERSION 2>/dev/null))."
        echo "[FIN] ok"; exit 0
    fi

    # 1. Copie de sécurité des données (les 5 dernières sont gardées)
    QUAND=$(date +%Y%m%d-%H%M%S)
    SAUV="sauvegardes/$QUAND"
    mkdir -p "$SAUV" && chmod 700 sauvegardes
    for f in .env ./*.json ./*.csv; do [ -f "$f" ] && cp -p "$f" "$SAUV/"; done
    ls -1dt sauvegardes/*/ 2>/dev/null | tail -n +6 | xargs -r rm -rf
    echo "Données sauvegardées dans $SAUV"

    # 2. Le nouveau code. Des fichiers modifiés à la main sont mis de côté, pas perdus.
    if ! git diff --quiet HEAD 2>/dev/null; then
        git -c user.name=planning-watch -c user.email=maj@localhost stash push --quiet -m "avant la mise à jour du $QUAND" \
            && echo "Des fichiers du programme avaient été modifiés : gardés de côté (git stash list)."
    fi
    if git merge-base --is-ancestor HEAD origin/main; then
        git merge --quiet --ff-only origin/main || echec "La mise à jour n'a pas pu s'appliquer."
    else
        git branch --force "avant-$QUAND" >/dev/null 2>&1
        git reset --quiet --hard origin/main || echec "La mise à jour n'a pas pu s'appliquer."
    fi

    # 3. Les vieilles versions suivaient l'historique et les codes avec le programme : on les remet
    for f in "$SAUV"/.env "$SAUV"/*.json "$SAUV"/*.csv; do
        [ -f "$f" ] && [ ! -e "$(basename "$f")" ] && cp -p "$f" .
    done

    # 4. Dépendances, puis essai à blanc ; au moindre souci, retour en arrière
    revenir() {
        git reset --quiet --hard "$AVANT"
        for f in "$SAUV"/*.json "$SAUV"/*.csv; do [ -f "$f" ] && [ ! -e "$(basename "$f")" ] && cp -p "$f" .; done
        echec "$1 L'ancienne version est remise en place, rien n'est perdu."
    }
    echo "Installation…"
    if [ -d venv ]; then ./venv/bin/pip install -q --disable-pip-version-check -r requirements.txt || revenir "Une dépendance ne s'installe pas."; fi
    ESSAI=$("$PY" serve_dashboard.py --verifier 2>&1) || revenir "La nouvelle version ne démarre pas (${ESSAI##*$'\n'})."

    rm -f version_info.json
    echo "Version $(cat VERSION) installée."
    echo "[FIN] ok"

    # 5. Redémarrage en dernier : il coupe ce script s'il a été lancé depuis le dashboard
    if command -v systemctl >/dev/null 2>&1 && systemctl cat planning-dashboard >/dev/null 2>&1; then
        sleep 2
        # 9>&- : le verrou n'est pas transmis au dashboard qui redémarre
        systemctl restart planning-dashboard 2>/dev/null 9>&- || sudo -n systemctl restart planning-dashboard 2>/dev/null 9>&- \
            || echo "Redémarre le dashboard : sudo systemctl restart planning-dashboard"
    fi
    exit 0
}
maj "$@"
