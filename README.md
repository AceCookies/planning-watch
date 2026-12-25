# planning-watch

**Ton planning de sûreté, ta paie et tes notes de service, surveillés tout seuls.**

![Le dashboard : prochaine prise de poste, calendrier et derniers changements](docs/planning.png)

- **Un horaire change ?** Tu es prévenu sur Discord et par email, avec le délai qu'il reste avant ta prise de poste.
- **Ton prochain salaire**, estimé avant la fiche de paie, ligne par ligne : nuits, dimanches, fériés, heures sup, paniers, primes.
- **Tes bulletins vérifiés** : il compare ce qu'on t'a payé avec tes heures, et te dit s'il manque quelque chose.
- **Les semaines pas encore publiées**, devinées à partir de ta rotation.
- **Les notes de service** avec leur PDF, ton planning dans l'agenda du téléphone, et des statistiques.

![Sur téléphone : planning, calendrier, paie et statistiques](docs/telephone.png)

*Les captures viennent de la démo : cet agent, ses horaires et ses salaires n'existent pas.*

---

## Comment ça marche

```mermaid
flowchart LR
  S["Site du personnel"] -->|"4 fois par jour"| V["Ton petit serveur<br/>planning-watch"]
  V --> A["Alertes<br/>Discord et email"]
  V --> D["Dashboard<br/>planning, paie, notes"]
  V --> G["Agenda<br/>de ton téléphone"]
```

L'outil se connecte au site avec ton identifiant, comme toi, et regarde ce qui a changé. Il ne valide rien à ta place, sauf si tu l'actives dans les réglages.

**Est-ce fait pour toi ?** Oui si tu es agent de sûreté (convention collective Prévention et sécurité) et que ton planning est affiché en tableau sur le site du personnel, une date par case. L'installateur te le dit tout de suite s'il ne trouve pas ton planning.

---

## Ce qu'il te faut

- **Tes accès au site du personnel**, ceux que tu utilises tous les jours.
- **Un petit serveur, appelé VPS** : environ 5 € par mois, c'est expliqué juste en dessous.
- **Un ordinateur**, seulement pour l'installation. Compte 15 minutes.

### C'est quoi, un VPS ?

C'est un petit ordinateur que tu loues chez un hébergeur et qui reste allumé jour et nuit. C'est lui qui va voir ton planning pendant que tu dors ou que tu travailles. Chez toi, tu n'as rien à laisser allumé.

1. Va chez un hébergeur, par exemple [OVHcloud](https://www.ovhcloud.com/fr/vps/), [PulseHeberg](https://pulseheberg.com/), [IONOS](https://www.ionos.fr/serveurs/vps) ou [LWS](https://www.lws.fr/).
2. Prends **le VPS le moins cher** : 1 ou 2 Go de mémoire suffisent. Choisis une offre sans engagement et regarde le prix *après* la promo.
3. Quand on te demande le système, choisis **Ubuntu 24.04** ou plus récent.
4. Tu reçois un email avec trois infos, garde-le :
   - **l'adresse IP**, quatre nombres comme `203.0.113.10`
   - **l'utilisateur**, souvent `root` ou `ubuntu`
   - **le mot de passe**

---

## Installation

### 1. Connecte-toi à ton serveur

- **Windows** : menu Démarrer, tape `Terminal`, ouvre-le.
- **Mac** : ouvre l'application `Terminal`.

Tape cette ligne avec **ton** utilisateur et **ton** adresse IP, puis Entrée :

```bash
ssh root@203.0.113.10
```

Réponds `yes` à la première question, puis colle le mot de passe. **Rien ne s'affiche pendant que tu le tapes, c'est normal.**

> Pour coller dans le terminal : clic droit sur Windows, Cmd + V sur Mac.

### 2. Colle cette ligne

```bash
sudo apt update && sudo apt install -y git && git clone https://github.com/AceCookies/planning-watch.git && cd planning-watch && bash installer.sh
```

L'installateur s'occupe de tout et te pose quelques questions. Il vérifie chaque réponse avant de passer à la suite.

| Il te demande | Où le trouver |
|---|---|
| L'adresse de ton planning | Ouvre ton planning dans ton navigateur et copie toute l'adresse, en haut |
| Ton identifiant et ton mot de passe | Ceux du site du personnel |
| Un webhook Discord *(facultatif)* | Dans Discord : ton salon → **Modifier le salon** → **Intégrations** → **Webhooks** → **Nouveau webhook** → **Copier l'URL** |
| Ton adresse Gmail *(facultatif)* | Il faut un [mot de passe d'application](https://myaccount.google.com/apppasswords), pas ton mot de passe habituel |
| Un mot de passe pour le dashboard | À inventer, différent des autres |

Tu t'es trompé quelque part ? Relance `bash installer.sh`, il garde ce qui est déjà bon.

### 3. Ouvre ton dashboard

L'installateur finit par une adresse du genre `http://203.0.113.10:8080`. Ouvre-la sur ton téléphone ou ton ordinateur : une **visite guidée** démarre toute seule. Le bouton **?** la relance quand tu veux, en entier ou juste pour la page où tu es.

![La visite guidée montre chaque partie du dashboard](docs/visite.png)

> **Comme une appli** : dans le menu de ton navigateur, choisis « Ajouter à l'écran d'accueil ».

---

## Régler ta paie

![La page Réglages](docs/reglages.png)

Chacun a ses barèmes : coefficient, mutuelle, transport, primes. Sans les tiens, l'estimation n'est pas la tienne.

**À la main.** Page **Réglages**, recopie ton dernier bulletin. Choisis ton coefficient, le taux horaire se remplit tout seul.

**Automatiquement, avec tes bulletins PDF.** C'est mieux : l'outil lit les barèmes et vérifie aussi chaque mois.

1. Installe [FileZilla](https://filezilla-project.org/) sur ton ordinateur.
2. Connecte-toi : hôte `sftp://` suivi de ton adresse IP, ton utilisateur et ton mot de passe.
3. Dépose tes PDF dans le dossier `planning-watch/bulletins`.
4. Dans le dashboard : **Synchroniser**, puis **Réglages** → **Reprendre mon dernier bulletin**.

Seuls les montants sont gardés, jamais ton nom, ton adresse ou ton numéro de sécu.

**Les tarifs changent (NAO, augmentation) ?** Modifie le taux et choisis « à partir de » quel mois. Les anciens mois gardent l'ancien tarif, et si l'augmentation est rétroactive, le rattrapage est calculé.

> L'estimation t'aide à prévoir et à vérifier. Elle ne remplace pas ton bulletin.

---

## Ton planning dans l'agenda du téléphone

Page **Réglages** → **Agenda** → **Créer mon adresse**, puis :

- **iPhone** : touche le lien proposé et accepte l'abonnement.
- **Google Agenda** : sur un ordinateur, à côté de « Autres agendas », clique sur **+** → **À partir de l'URL**, et colle l'adresse. Il apparaît ensuite sur ton téléphone.

L'agenda se met à jour tout seul, mais Google peut mettre une demi-journée à voir un changement. Pour la dernière minute, ce sont les alertes Discord et email qui comptent.

---

## Mises à jour

Quand une nouvelle version sort, un point apparaît sur la page **Synchro** : clique sur **Installer la mise à jour**. Tu peux aussi les rendre automatiques dans les réglages, ou taper sur le serveur :

```bash
cd planning-watch && bash update.sh
```

Tes données et tes réglages ne bougent pas. Une copie de sécurité est faite avant, et si la nouvelle version ne démarre pas, l'ancienne revient toute seule.

---

## Tes données

- **Tout reste sur ton serveur.** Il parle seulement à ton site du personnel, à Discord, à ta boîte mail, à GitHub pour les mises à jour, et à Google si tu l'actives.
- **Tes mots de passe** sont dans le fichier `.env` du serveur. Le dashboard ne les affiche jamais.
- **Rien de personnel ne part sur GitHub**, même par erreur : seuls les fichiers du programme sont autorisés.
- **Le dashboard est protégé** par ton mot de passe, et bloque les essais en rafale.

### Passer en https (conseillé)

Au départ, l'adresse commence par `http://` : ton mot de passe n'est pas chiffré en route, donc évite le wifi public. Pour le protéger, il te faut un nom, comme `monplanning.duckdns.org`.

1. Crée un nom gratuit sur [duckdns.org](https://www.duckdns.org/) et mets-y l'adresse IP de ton serveur. Si tu as déjà un nom de domaine, il marche aussi.
2. Sur le serveur, colle ces lignes avec **ton** nom (et ton port, si l'installateur t'en a donné un autre que 8080) :

```bash
sudo apt install -y caddy
printf 'monplanning.duckdns.org {\n    reverse_proxy localhost:8080\n}\n' | sudo tee /etc/caddy/Caddyfile
sudo systemctl restart caddy
```

3. Ouvre `https://monplanning.duckdns.org`. Quand ça marche, ferme l'ancienne porte :

```bash
cd planning-watch && echo 'DASHBOARD_ADRESSE=127.0.0.1' >> .env && sudo systemctl restart planning-dashboard
```

En https, tu peux déposer tes bulletins directement dans la page **Paie**, sans FileZilla. Si ton agenda était déjà abonné, redonne-lui la nouvelle adresse, dans **Réglages**.

> Ces lignes remplacent la configuration de Caddy. Si ton serveur héberge déjà un site web, ajoute plutôt une redirection vers le port 8080 dans sa configuration.

---

## Ça ne marche pas ?

| Problème | Solution |
|---|---|
| Le dashboard ne s'ouvre pas | Sur le serveur : `sudo systemctl restart planning-dashboard`. Toujours rien ? Vérifie que le port 8080 est ouvert dans le pare-feu de ton hébergeur |
| Tu as changé de mot de passe sur le site | `cd planning-watch && bash installer.sh`, et réponds `n` quand il propose de garder l'ancien |
| Tu as oublié le mot de passe du dashboard | `nano planning-watch/.env`, change la ligne `DASHBOARD_PASSWORD` (Ctrl + O, Entrée, Ctrl + X). Pas besoin de redémarrer |
| Tu ne reçois plus d'alertes | Page **Synchro** : elle dit si le dernier passage a marché, et chaque connexion a son bouton **Tester** |
| « Un document bloque ton planning » | Le site attend que tu valides un document. Fais-le sur le site, puis relance une synchro |
| L'estimation de paie est fausse | Compare la page **Réglages** avec ton bulletin, ou ajoute-le en PDF |

**Voir ce qui se passe** : `tail -30 planning-watch/planning_watch.log`

**Tout enlever** : `crontab -e` pour effacer la ligne `planning_watch.py`, puis `sudo systemctl disable --now planning-dashboard`, puis `rm -rf planning-watch`.

---

## Pour aller plus loin

<details>
<summary><b>Écrire directement dans Google Agenda</b> (plus réactif, mais plus long à installer)</summary>

<br>

L'abonnement suffit à presque tout le monde. Avec cette méthode, un changement est écrit dans ton agenda dès qu'il est repéré, avec tes rappels.

1. Va sur [console.cloud.google.com](https://console.cloud.google.com/) et crée un projet.
2. Cherche **Google Calendar API** et clique sur **Activer**.
3. Ouvre **Google Auth Platform**, choisis **Externe**, et ajoute ton adresse Gmail dans les utilisateurs de test.
4. **Clients** → **Créer un client** → **Application de bureau**. Télécharge le fichier JSON, renomme-le `oauth_client.json` et dépose-le dans le dossier `planning-watch` avec FileZilla.
5. Sur **ton ordinateur**, connecte-toi avec cette ligne, qui laisse passer l'autorisation :

   ```bash
   ssh -L 8765:localhost:8765 root@203.0.113.10
   ```

6. Sur le serveur, lance ceci, ouvre l'adresse affichée et accepte :

   ```bash
   cd planning-watch && ./venv/bin/python planning_watch.py --autoriser-google
   ```

7. Dans le dashboard : **Réglages** → **Agenda** → **Écrire directement dans Google Agenda**.

**À savoir** : tant que ton projet Google est en mode test, Google coupe l'accès au bout de 7 jours. Il faut cliquer sur **Publier l'application**, dans **Audience**. En octobre 2026, ce bouton était grisé sur certains comptes personnels : dans ce cas, garde l'abonnement.

</details>

<details>
<summary><b>Essayer sans rien configurer</b></summary>

<br>

La démo montre tout le dashboard avec des données inventées :

```bash
./venv/bin/python serve_dashboard.py --demo
```

</details>

<details>
<summary><b>Que fait chaque fichier ?</b></summary>

<br>

| Fichier | Rôle |
|---|---|
| `installer.sh`, `update.sh` | Installation et mises à jour |
| `planning_watch.py` | Va voir le site, repère les changements, envoie les alertes |
| `serve_dashboard.py` | Le serveur du dashboard : connexion, réglages, sécurité |
| `dashboard.py`, `contexte.py` | Rassemblent ce qui s'affiche |
| `paie.py` | Tout le calcul de paie et le contrôle des bulletins |
| `bulletins.py`, `maj_releves.py` | Lisent les bulletins et les relevés d'activité |
| `cycle_predict.py` | Devine les semaines pas encore publiées |
| `agenda_ics.py` | L'abonnement pour l'agenda du téléphone |
| `reglages.py`, `stockage.py`, `versions.py` | Réglages, fichiers, mises à jour |
| `demo.py` | Les données inventées de la démo |
| `static/` | L'interface |

Commandes utiles, dans le dossier `planning-watch` :

```bash
./venv/bin/python planning_watch.py                 # un passage tout de suite
./venv/bin/python planning_watch.py --test site     # ou discord, email, agenda
./venv/bin/python maj_releves.py                    # récupère les relevés d'activité
```

</details>
