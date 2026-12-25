<div align="center">

<img src="static/icone-192.png" width="88" alt="">

# planning-watch

**Ton planning change ? Tu es prévenu.**<br>
Il surveille ton planning de sûreté, estime ta prochaine paie et vérifie tes bulletins.

<a href="#installer"><img src="docs/bouton-installer.svg" height="42" alt="Installer"></a>&nbsp;
<a href="#voir"><img src="docs/bouton-voir.svg" height="42" alt="Voir ce que ça fait"></a>&nbsp;
<a href="#aide"><img src="docs/bouton-aide.svg" height="42" alt="Ça coince ?"></a>

<br>

<img src="docs/semaine.svg" width="760" alt="Une semaine de planning. Le poste du vendredi passe de 14:30-22:30 à 05:00-12:30, et une alerte arrive : 17 h avant ta prise de poste.">

</div>

<br>

<a name="voir"></a>

## À quoi ça sert

<p align="center">
<img src="docs/carte-planning.png" width="400" alt="Le planning tombe : il s'affiche en couleurs. La suite, pas encore publiée, est devinée en pointillés.">
<img src="docs/carte-changement.png" width="400" alt="Un horaire change : tu sais lequel, et le temps qu'il te reste pour te retourner.">
<img src="docs/carte-paie.png" width="400" alt="La paie approche : tu connais déjà ton net, ligne par ligne.">
<img src="docs/carte-bulletin.png" width="400" alt="Le bulletin arrive : il est comparé à tes heures. S'il manque 26 €, tu le vois.">
</p>

Tu as aussi **les notes de service** avec leur PDF, **ton planning dans l'agenda** de ton téléphone et **tes statistiques**. Les alertes arrivent sur Discord, par email, ou les deux.

<p align="center">
<img src="docs/ecrans.png" width="800" alt="Le dashboard sur un ordinateur et sur un téléphone.">
<br>
<sub>Toutes les images viennent de la démo : cet agent, ses horaires et ses salaires n'existent pas.</sub>
</p>

> **C'est fait pour toi si** tu es agent de sûreté (convention Prévention et sécurité) et que ton planning s'affiche en tableau sur le site du personnel. L'installateur vérifie tout de suite qu'il arrive à le lire.

<br>

## Installer

Tu n'as jamais fait ça ? C'est prévu, il n'y a que quatre étapes. Prends un ordinateur juste pour aujourd'hui, ensuite tout se passe sur ton téléphone.

### <img src="docs/etape-1.svg" width="32" align="absmiddle" alt="1."> Loue un petit serveur

<p align="center"><img src="docs/serveur.svg" width="760" alt="Ton serveur, allumé jour et nuit, regarde le site du personnel 4 fois par jour et prévient ton téléphone."></p>

Un serveur (on dit aussi **VPS**), c'est un petit ordinateur qui reste allumé jour et nuit chez un hébergeur. Il regarde ton planning à ta place, même quand ton PC est éteint.

| Où le louer | Le moins cher |
|---|---|
| [OVHcloud](https://www.ovhcloud.com/fr/vps/) | environ 4,60 € par mois |
| [PulseHeberg](https://pulseheberg.com/fr/cloud) | 5 € par mois |
| [IONOS](https://www.ionos.fr/serveurs/vps) | 6 € par mois, plus 10 € au départ |

<sub>Prix TTC relevés en décembre 2026.</sub>

Le premier prix suffit largement. Au moment de commander, choisis **Ubuntu 24.04** comme système. Tu reçois ensuite un email avec trois infos à garder sous la main :

<p align="center"><img src="docs/email.png" width="620" alt="L'email de l'hébergeur contient A, l'adresse IP, B, l'utilisateur, et C, le mot de passe."></p>

### <img src="docs/etape-2.svg" width="32" align="absmiddle" alt="2."> Connecte-toi dessus

Ouvre l'application **Terminal** : dans le menu Démarrer sur Windows (ou **PowerShell** sur les plus anciens), dans les Applications sur Mac.

Tape cette ligne avec **ton** utilisateur (B) et **ton** adresse IP (A), puis Entrée :

```bash
ssh root@203.0.113.10
```

Voilà ce que tu dois voir :

<p align="center"><img src="docs/connexion.png" width="800" alt="Le terminal demande une confirmation : tape yes. Puis il demande le mot de passe : rien ne s'affiche pendant que tu le tapes, c'est normal. À la fin, tu es sur ton serveur."></p>

> **Pour coller dans le terminal** : clic droit sur Windows, Cmd + V sur Mac.<br>
> **On te demande de changer le mot de passe ?** Tape l'ancien, puis le nouveau deux fois.

### <img src="docs/etape-3.svg" width="32" align="absmiddle" alt="3."> Colle cette ligne

```bash
sudo apt update && sudo apt install -y git && git clone https://github.com/AceCookies/planning-watch.git && cd planning-watch && bash installer.sh
```

L'installateur fait tout le travail. Il te pose juste quelques questions, et vérifie chaque réponse avant de continuer.

| Il te demande | Où le trouver |
|---|---|
| **L'adresse de ton planning** | Ouvre ton planning dans ton navigateur et copie l'adresse, tout en haut |
| **Ton identifiant et ton mot de passe** | Ceux du site du personnel |
| **Un webhook Discord**<br><sub>facultatif</sub> | Dans Discord, sur ton salon : Modifier le salon, Intégrations, Webhooks, Nouveau webhook, Copier l'URL |
| **Ton adresse Gmail**<br><sub>facultatif</sub> | Avec un [mot de passe d'application](https://myaccount.google.com/apppasswords), pas ton mot de passe habituel |
| **Un mot de passe pour le dashboard** | Tu l'inventes, différent des autres |

<details>
<summary><b>Voir une installation complète</b></summary>
<br>
<p align="center"><img src="docs/installation.png" width="800" alt="Une installation du début à la fin. Elle se termine par : C'est prêt, ouvre http://203.0.113.10:8080"></p>
</details>

Tu t'es trompé ? Relance `bash installer.sh`, il garde ce qui est déjà bon.

### <img src="docs/etape-4.svg" width="32" align="absmiddle" alt="4."> Ouvre ton dashboard

L'installateur finit par une adresse, du genre `http://203.0.113.10:8080`. Ouvre-la **sur ton téléphone** et connecte-toi.

<p align="center"><img src="docs/visite.png" width="760" alt="Sur le téléphone : tu te connectes, et la visite guidée commence."></p>

Une **visite guidée** démarre toute seule et te montre chaque page. Tu peux la revoir quand tu veux avec le bouton **?** en haut.

Pour l'avoir comme une appli, ouvre le menu de ton navigateur et choisis **Ajouter à l'écran d'accueil**.

C'est fini, tu peux ranger l'ordinateur. Il reste une chose importante à faire, juste en dessous : **mettre tes propres chiffres** pour la paie.

<br>

## Et maintenant ?

<details open>
<summary><h3>&nbsp;Règle ta paie</h3></summary>

<img src="docs/reglages.png" width="330" align="right" alt="La page Réglages, avec le coefficient, le taux horaire et les primes.">

Coefficient, mutuelle, transport, primes : chacun a les siens. Tant que tu ne les as pas mis, l'estimation n'est pas la tienne.

**À la main.** Ouvre la page **Réglages** et recopie ton dernier bulletin. Choisis ton coefficient, le taux horaire se remplit tout seul.

**Avec tes bulletins PDF.** C'est mieux : il lit les chiffres lui-même, et il vérifie aussi tous tes mois passés.

1. Installe [FileZilla](https://filezilla-project.org/) sur ton ordinateur.
2. Connecte-toi : dans Hôte, mets `sftp://` suivi de ton adresse IP, puis ton utilisateur et ton mot de passe.
3. Dépose tes PDF dans le dossier `planning-watch/bulletins`.
4. Dans le dashboard, appuie sur **Synchroniser**, puis sur **Reprendre mon dernier bulletin** dans les Réglages.

Seuls les montants sont gardés. Jamais ton nom, ton adresse ou ton numéro de sécu.

**Une augmentation ?** Change le taux et choisis à partir de quel mois. Les anciens mois gardent l'ancien tarif, et si elle est rétroactive, le rattrapage est calculé.

<br clear="both">

> **L'estimation t'aide à prévoir et à vérifier.** Elle ne remplace pas ton bulletin.

</details>

<details>
<summary><h3>&nbsp;Mets-le dans ton agenda</h3></summary>

<img src="docs/agenda.png" width="330" align="right" alt="La page Réglages donne une adresse à copier dans ton agenda.">

Dans **Réglages**, partie **Agenda**, appuie sur **Créer mon adresse**. Ensuite :

- **iPhone** : touche le lien proposé et accepte l'abonnement.
- **Google Agenda** : sur un ordinateur, à côté de « Autres agendas », clique sur **+**, puis **À partir de l'URL**, et colle l'adresse. Il apparaît ensuite sur ton téléphone.

Tes postes et tes congés se mettent à jour tout seuls. Google peut quand même mettre une demi-journée à voir un changement : pour la dernière minute, fie-toi aux alertes.

<br clear="both">

</details>

<details>
<summary><h3>&nbsp;Garde-le à jour</h3></summary>

<img src="docs/mise-a-jour.png" width="330" align="right" alt="La page Synchro annonce une nouvelle version, avec un bouton pour l'installer.">

Quand une nouvelle version sort, un point apparaît sur la page **Synchro**. Appuie sur **Installer la mise à jour**, et c'est tout.

Tes données et tes réglages ne bougent pas. Une copie de sécurité est faite avant, et si la nouvelle version ne démarre pas, l'ancienne revient toute seule.

Tu préfères le terminal ? `cd planning-watch && bash update.sh`

<br clear="both">

</details>

<br>

<a name="aide"></a>

## Ça coince ?

Clique sur ton problème.

<details>
<summary><b>Le dashboard ne s'ouvre pas</b></summary>
<br>

Relance-le depuis le serveur :

```bash
sudo systemctl restart planning-dashboard
```

Toujours rien ? Certains hébergeurs ont un pare-feu dans leur espace client : autorise le port `8080`.

</details>

<details>
<summary><b>J'ai changé de mot de passe sur le site du personnel</b></summary>
<br>

```bash
cd planning-watch && bash installer.sh
```

Réponds `n` quand il te propose de garder l'ancien identifiant.

</details>

<details>
<summary><b>J'ai oublié le mot de passe du dashboard</b></summary>
<br>

```bash
nano planning-watch/.env
```

Change la ligne `DASHBOARD_PASSWORD`, puis Ctrl + O, Entrée, Ctrl + X. Pas besoin de redémarrer.

</details>

<details>
<summary><b>Je ne reçois plus d'alertes</b></summary>
<br>

Ouvre la page **Synchro** : elle dit si le dernier passage a marché, et chaque connexion a son bouton **Tester**.

</details>

<details>
<summary><b>« Un document bloque ton planning »</b></summary>
<br>

Le site du personnel attend que tu valides un document. Fais-le sur le site, puis appuie sur **Synchroniser**.

</details>

<details>
<summary><b>L'estimation de paie est fausse</b></summary>
<br>

Compare la page **Réglages** avec ton dernier bulletin, ou ajoute-le en PDF : les chiffres se remplissent tout seuls.

</details>

<details>
<summary><b>Je veux tout enlever</b></summary>
<br>

Tape `crontab -e` et efface la ligne qui contient `planning_watch.py`. Ensuite :

```bash
sudo systemctl disable --now planning-dashboard && rm -rf planning-watch
```

</details>

<br>

## Tes données restent chez toi

- **Tout est sur ton serveur.** Il ne parle qu'à ton site du personnel, à Discord, à ta boîte mail, à GitHub pour les mises à jour, et à Google si tu l'actives.
- **Tes mots de passe** restent dans un fichier du serveur, le dashboard ne les affiche jamais.
- **Il ne valide rien à ta place** sur le site du personnel, sauf si tu l'actives.
- **Le dashboard est fermé par ton mot de passe** et bloque les essais en rafale.

<details>
<summary><b>Protéger la connexion avec https (conseillé)</b></summary>
<br>

Au départ, ton adresse commence par `http://` : ton mot de passe n'est pas chiffré en route, donc évite le wifi public. Pour le protéger, il te faut un nom, comme `monplanning.duckdns.org`.

1. Crée un nom gratuit sur [duckdns.org](https://www.duckdns.org/) et mets-y l'adresse IP de ton serveur. Si tu as déjà un nom de domaine, il marche aussi.
2. Sur le serveur, colle ces lignes avec **ton** nom, et ton port si l'installateur t'en a donné un autre que 8080 :

```bash
sudo apt install -y caddy
printf 'monplanning.duckdns.org {\n    reverse_proxy localhost:8080\n}\n' | sudo tee /etc/caddy/Caddyfile
sudo systemctl restart caddy
```

3. Ouvre `https://monplanning.duckdns.org`. Quand ça marche, ferme l'ancienne porte :

```bash
cd planning-watch && echo 'DASHBOARD_ADRESSE=127.0.0.1' >> .env && sudo systemctl restart planning-dashboard
```

En https, tu peux déposer tes bulletins directement dans la page **Paie**, sans FileZilla. Si ton agenda était déjà abonné, redonne-lui la nouvelle adresse.

> **Ces lignes remplacent la configuration de Caddy.** Si ton serveur héberge déjà un site web, ajoute plutôt une redirection vers le port 8080 dans sa configuration.

</details>

<br>

## Pour les curieux

<details>
<summary><b>Essayer la démo</b></summary>
<br>

Tout le dashboard avec des données inventées, sans rien configurer :

```bash
./venv/bin/python serve_dashboard.py --demo
```

</details>

<details>
<summary><b>Écrire directement dans Google Agenda</b></summary>
<br>

L'abonnement suffit à presque tout le monde. Avec cette méthode, un changement est écrit dans ton agenda dès qu'il est repéré, avec tes rappels.

1. Va sur [console.cloud.google.com](https://console.cloud.google.com/) et crée un projet.
2. Cherche **Google Calendar API** et clique sur **Activer**.
3. Ouvre **Google Auth Platform**, choisis **Externe**, et ajoute ton adresse Gmail dans les utilisateurs de test.
4. **Clients**, **Créer un client**, **Application de bureau**. Télécharge le fichier JSON, renomme-le `oauth_client.json` et dépose-le dans le dossier `planning-watch` avec FileZilla.
5. Sur **ton ordinateur**, connecte-toi avec cette ligne, qui laisse passer l'autorisation :

   ```bash
   ssh -L 8765:localhost:8765 root@203.0.113.10
   ```

6. Sur le serveur, lance ceci, ouvre l'adresse affichée et accepte :

   ```bash
   cd planning-watch && ./venv/bin/python planning_watch.py --autoriser-google
   ```

7. Dans le dashboard : **Réglages**, **Agenda**, **Écrire directement dans Google Agenda**.

Tant que ton projet Google est en mode test, Google coupe l'accès au bout de 7 jours. Il faut cliquer sur **Publier l'application**, dans **Audience**. En octobre 2026, ce bouton était grisé sur certains comptes personnels : dans ce cas, garde l'abonnement.

</details>

<details>
<summary><b>Commandes utiles</b></summary>
<br>

Dans le dossier `planning-watch` :

```bash
./venv/bin/python planning_watch.py                 # un passage tout de suite
./venv/bin/python planning_watch.py --test site     # ou discord, email, agenda
./venv/bin/python maj_releves.py                    # récupère les relevés d'activité
tail -30 planning_watch.log                         # ce qui s'est passé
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
| `paie.py` | Le calcul de la paie et le contrôle des bulletins |
| `bulletins.py`, `maj_releves.py` | Lisent les bulletins et les relevés d'activité |
| `cycle_predict.py` | Devine les semaines pas encore publiées |
| `agenda_ics.py` | L'abonnement pour l'agenda du téléphone |
| `reglages.py`, `stockage.py`, `versions.py` | Réglages, fichiers, mises à jour |
| `demo.py` | Les données inventées de la démo |
| `static/` | L'interface |

</details>

<br>

<div align="center"><sub>Outil personnel, sans lien avec un employeur ou un hébergeur.</sub></div>
