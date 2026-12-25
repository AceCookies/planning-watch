#!/bin/bash
# ╔══════════════════════════════════════════════════════════════════╗
# ║   🔄 planning-watch — Mise à jour depuis GitHub                   ║
# ║   Récupère la dernière version du code sans toucher à tes données.║
# ║   Lance-le avec :   bash update.sh                                ║
# ╚══════════════════════════════════════════════════════════════════╝
set -e
cd "$(dirname "$0")"

echo "🔄 Mise à jour de planning-watch..."
echo ""

# 1. Sauvegarde de sécurité de la config
if [ -f .env ]; then
    cp .env .env.backup
    echo "💾 Sauvegarde de ton .env → .env.backup"
fi

# 2. Récupérer la dernière version du code depuis GitHub
echo "📥 Récupération de la dernière version..."
git fetch origin
git pull --no-edit origin main

# 3. Mettre à jour les dépendances Python (au cas où)
if [ -d venv ]; then
    echo "📦 Vérification des dépendances..."
    ./venv/bin/pip install -q --upgrade \
        requests beautifulsoup4 pdfplumber python-dotenv \
        google-auth google-auth-oauthlib google-api-python-client 2>/dev/null || true
fi

# 4. Redémarrer le dashboard (s'il tourne en service)
if systemctl list-units --type=service 2>/dev/null | grep -q planning-dashboard; then
    echo "🔁 Redémarrage du dashboard..."
    systemctl restart planning-dashboard 2>/dev/null || sudo systemctl restart planning-dashboard
fi

# 5. Régénérer le dashboard avec le nouveau code
if [ -d venv ]; then
    ./venv/bin/python -c "import dashboard; dashboard.generate()" 2>/dev/null || true
fi

echo ""
echo "✅ Mise à jour terminée ! Tu es sur la dernière version."
echo "   Tes données (.env, planning, paie…) n'ont pas été touchées."
