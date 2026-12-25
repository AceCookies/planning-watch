<div align="center">

# 🛡️ planning-watch

### Ton planning de travail, surveillé et automatisé

Reçois une alerte à **chaque changement**, synchronise tout dans ton **agenda**,
et garde un œil sur ta **paie** — sans jamais y penser.

<br>

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Statut](https://img.shields.io/badge/statut-en%20production-2ecc71?style=for-the-badge)
![Auto](https://img.shields.io/badge/100%25-automatique-blue?style=for-the-badge)

<br>

[**Ce que ça fait**](#-ce-que-ça-fait) ·
[**Aperçu**](#️-aperçu) ·
[**Installation**](#-installation-en-6-étapes) ·
[**Mise à jour**](#-mettre-à-jour) ·
[**Sécurité**](#-confidentialité--sécurité)

</div>

---

## 📖 En deux mots

**planning-watch** se connecte à ton site du personnel, surveille ton planning
en continu, et agit pour toi :

> 🔔 Un créneau change ? → **tu es prévenu dans la minute** (Discord + email)
> 📅 Un nouveau jour tombe ? → **il apparaît dans ton Google Agenda**
> 📄 Une note de service arrive ? → **tu la reçois avec son PDF**
> 💰 Fin du mois ? → **ton salaire estimé est déjà calculé**

Le tout tourne **tout seul**, 4 fois par jour, 7 jours sur 7, sur un petit serveur.
Tu n'as plus jamais à aller vérifier ton planning à la main.

---

## ✨ Ce que ça fait

| | Fonction | En clair |
|:---:|---|---|
| 🔔 | **Alertes instantanées** | Discord + email dès qu'un horaire bouge ou qu'une note arrive |
| 📅 | **Sync agenda** | Chaque vacation ajoutée à Google Agenda, avec une couleur par type |
| 📄 | **Notes de service** | Récupérées, archivées et notifiées — PDF joint inclus |
| 💰 | **Salaire estimé** | Le net du mois en cours, calculé depuis les horaires déjà connus |
| 🔍 | **Contrôle de paie** | Compare ton bulletin aux heures réellement travaillées |
| 🔮 | **Prédiction** | Anticipe tes jours ON/OFF et créneaux via le cycle de rotation |
| 🖥️ | **Dashboard web** | Une interface claire à onglets, protégée par mot de passe |

---

## 🖼️ Aperçu

Le dashboard réunit tout sur **une page, en 4 onglets.**

<table>
<tr>
<td width="50%" valign="top">

### 📋 Planning
Calendrier mensuel lisible. Une **ligne rouge** sépare ton planning réel
(publié) de la prédiction (en pointillés).

![Planning](docs/tab_planning.png)

</td>
<td width="50%" valign="top">

### 💰 Paie
Ton salaire estimé du mois + le contrôle de chaque paie passée,
avec un verdict clair : conforme ✅ ou à vérifier ⚠️.

![Paie](docs/tab_paie.png)

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 📝 Notes
L'historique de tes notes de service, rangées par type
(paie, consignes, codes…).

![Notes](docs/tab_notes.png)

</td>
<td width="50%" valign="top">

### 📊 Stats
Les tendances : fréquence des changements, répartition de tes
créneaux et horaires.

![Stats](docs/tab_stats.png)

</td>
</tr>
</table>

---

## 🖥️ D'abord : il te faut un petit « serveur »

> **C'est quoi ?** Un ordinateur allumé **en permanence** qui fait tourner le
> programme à ta place, même quand ton PC et ton téléphone sont éteints.
> C'est lui qui surveille ton planning 24h/24.

Tu as le choix — du plus simple au plus bricoleur :

| Solution | Prix | Pour qui |
|---|---|---|
| **VPS** *(serveur loué dans le cloud)* | ~3-5 €/mois | 👍 **Le plus simple.** Louer chez [Hetzner](https://www.hetzner.com/cloud), [OVH](https://www.ovhcloud.com/fr/vps/), [PulseHeberg](https://pulseheberg.com)… Tu reçois une adresse IP et un accès, rien à installer chez toi. |
| **Raspberry Pi** *(mini-ordinateur chez toi)* | ~50 € une fois | 🔧 Tu as un Pi qui traîne ? Parfait, il consomme presque rien. |
| **Vieux PC / NAS / homelab** | gratuit | 🏠 Un vieil ordi qui peut rester allumé fait très bien l'affaire. |

> 💡 **Le plus accessible = un VPS.** Tu crées un compte chez un hébergeur,
> tu prends le plus petit serveur (1 cœur, 1 Go de RAM suffisent), tu choisis
> **Ubuntu** comme système, et tu reçois par email une adresse IP + un accès.
> C'est tout — pas besoin de matériel chez toi.

---

## 🚀 Installation en 6 étapes

> ### ⏱️ Compte ~10 minutes
> **Pré-requis :** ton serveur doit avoir **Python 3.10+** et **git**.
> *(Sur Ubuntu : `sudo apt update && sudo apt install python3 python3-venv git -y`)*

<br>

### 1️⃣ · Récupérer le code

```bash
git clone https://github.com/AceCookies/planning-watch.git
cd planning-watch
```

### 2️⃣ · Préparer l'environnement Python

```bash
python3 -m venv venv
source venv/bin/activate
pip install requests beautifulsoup4 pdfplumber python-dotenv \
            google-auth google-auth-oauthlib google-api-python-client
```

### 3️⃣ · Configurer *(l'étape qui compte)*

```bash
cp .env.example .env
nano .env     # ✏️ remplis avec tes infos
```

<details>
<summary><b>📝 Clique ici pour voir ce que contient le <code>.env</code></b></summary>

<br>

| Variable | À remplir avec |
|---|---|
| `SITE_URL` · `SITE_LOGIN` · `SITE_PASSWORD` | L'adresse et tes identifiants du site du personnel |
| `DISCORD_WEBHOOK_URL` | L'URL d'un webhook Discord — *salon → Intégrations → Webhooks → Nouveau* |
| `SMTP_HOST` · `SMTP_USER` · `SMTP_PASSWORD` · `EMAIL_TO` | Ton serveur mail *(Gmail : un **mot de passe d'application**)* |
| `GCAL_CALENDAR_ID` | `primary` pour ton agenda principal |
| `DASHBOARD_USER` · `DASHBOARD_PASSWORD` | Un login/mot de passe pour protéger ton dashboard |

> 💡 Tout est optionnel sauf le site : pas de Discord ? Laisse vide, tu auras
> juste l'email. Pas d'agenda ? Mets `GCAL_ENABLED=false`.

</details>

### 4️⃣ · Connecter Google Agenda *(optionnel)*

<details>
<summary><b>📅 Clique ici pour les étapes Google</b></summary>

<br>

1. Récupère un fichier **`oauth_client.json`** depuis
   [Google Cloud Console](https://console.cloud.google.com) *(API Calendar activée)*
   et dépose-le dans le dossier.
2. Lance une première fois : `python3 planning_watch.py`
3. Suis le lien affiché, autorise l'accès → un `token.json` se crée tout seul. ✅

> ⏭️ Pas besoin de l'agenda ? Saute cette étape, mets `GCAL_ENABLED=false`
> dans le `.env`.

</details>

### 5️⃣ · Mettre en pilote automatique

```bash
crontab -e
```

Ajoute cette ligne *(vérifie à 8h, 12h, 17h et 21h, tous les jours)* :

```cron
0 8,12,17,21 * * * cd /root/planning-watch && ./venv/bin/python planning_watch.py >> cron.log 2>&1
```

### 6️⃣ · Lancer le dashboard web

```bash
sudo cp planning-dashboard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now planning-dashboard
```

<div align="center">

🎉 **C'est en ligne !** Ouvre **`http://<ip-de-ton-serveur>:8080`**

</div>

---

## 🔄 Rester à jour

Le projet évolue. Pour récupérer la **dernière version** sur ton serveur,
une seule commande :

```bash
cd planning-watch && bash update.sh
```

Ce script :
- 💾 sauvegarde ton `.env` *(au cas où)*
- 📥 récupère le dernier code depuis GitHub
- 📦 met à jour les dépendances
- 🔁 redémarre le dashboard

> ✅ **Tes données ne sont jamais touchées.** La mise à jour ne récupère que
> le code — ton `.env`, ton planning, ton historique de paie et tes fichiers
> Google restent intacts *(ils ne sont pas sur GitHub, voir [Sécurité](#-confidentialité--sécurité))*.

<details>
<summary><b>🔔 Être prévenu des nouvelles versions</b></summary>

<br>

Sur la page GitHub du projet, clique sur **Watch** (en haut à droite) →
**Custom** → coche **Releases**. GitHub t'enverra un email à chaque
nouvelle version. Tu n'auras plus qu'à lancer `bash update.sh`.

</details>

**Repartir de zéro sur une nouvelle machine ?** Refais l'installation
ci-dessus — le code revient de GitHub. Tu n'auras qu'à recréer ton `.env`
et tes fichiers Google *(jamais sur GitHub)*.

---

## 🔒 Confidentialité & sécurité

Ce dépôt **ne contient aucune donnée personnelle, aucun identifiant, aucun secret.**
Tout ce qui est sensible est exclu automatiquement *(voir [`.gitignore`](.gitignore))* :

| 🔑 Secrets | 🧾 Données personnelles |
|---|---|
| `.env` | Bulletins de paie |
| `token.json` | Relevés d'activité |
| `oauth_client.json` | Historique de salaire |

> ⚠️ **Règle d'or :** ces fichiers ne doivent **jamais** être poussés sur GitHub,
> même en dépôt privé. Pour les sauvegarder, utilise un stockage chiffré à part
> (NAS, homelab, disque chiffré…).

---

## 🧩 Sous le capot

<details>
<summary><b>📂 Structure du projet</b></summary>

<br>

```
planning-watch/
├── planning_watch.py          # 🧠 Cerveau : surveillance, alertes, sync agenda
├── dashboard.py               # 🖥️  Génère la page du dashboard
├── serve_dashboard.py         # 🌐 Petit serveur web (protégé par mot de passe)
├── cycle_predict.py           # 🔮 Prédiction du planning (cycle de rotation)
├── previsionnel_paie.py       # 💰 Estimation du salaire du mois
├── gen_verif_cycles.py        # 🔍 Contrôle de paie
├── maj_releves.py             # 📥 Récupère et lit les relevés d'activité
├── planning-dashboard.service # ⚙️  Service systemd
├── .env.example               # 📝 Modèle de configuration
└── docs/                      # 🖼️  Captures d'écran
```

</details>

<details>
<summary><b>📐 Comment la paie est calculée</b></summary>

<br>

Les calculs suivent une **convention collective de sécurité privée** type :

| Élément | Barème |
|---|---|
| Majoration nuit *(21h–6h)* | **+25 %** |
| Majoration dimanche | **+50 %** |
| Panier | par jour travaillé |
| Base mensualisée | **151,67 h** |

Les variables *(nuit, dimanche, paniers)* sont décomptées sur le **mois calendaire
travaillé** et payées le mois suivant. Les barèmes sont **ajustables** dans
`previsionnel_paie.py`.

> ℹ️ Ces valeurs sont des réglages par défaut à adapter à **ta** convention.

</details>

---

<div align="center">

**Fait pour un usage personnel** · Non affilié à un quelconque employeur

<sub>🤖 Développé avec l'aide de Claude</sub>

</div>
