#!/usr/bin/env python3
"""
contexte.py — Rassemble toutes les sources pour savoir ce qu'on sait de chaque jour.

Du plus sûr au moins sûr : relevé officiel d'un mois soldé, planning publié,
historique des changements, puis prédiction par la rotation de 8 semaines.
Le relevé d'un mois en cours, lui, est en retard sur le planning : il ne sert
que pour les jours passés dont on n'a pas le planning.
"""

import csv
from collections import Counter
from datetime import date, datetime, timedelta

import bulletins as mod_bulletins
import cycle_predict
import maj_releves
import paie
import reglages
import stockage

ETAT = "planning_state.json"
ARCHIVE = "planning_archive.json"
HISTORIQUE = "historique_complet.csv"
HORIZON = 63                    # nombre de jours prédits après le planning publié
RETARD = 15                     # jours de retard possibles du relevé sur le planning


def _d(s: str) -> date:
    return datetime.strptime(s, "%d/%m/%Y").date()


def _recule(edition: str, jours: int) -> str:
    return (datetime.fromisoformat(edition) - timedelta(days=jours)).isoformat()


def changements() -> list:
    """Historique des changements, du plus ancien au plus récent."""
    out = []
    try:
        with stockage.chemin(HISTORIQUE).open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f, delimiter=";"):
                try:
                    out.append({"detecte": datetime.strptime(r["detecte_le"], "%d/%m/%Y %H:%M"),
                                "jour": _d(r["jour_concerne"]), "avant": r["avant"] or "",
                                "apres": r["apres"] or ""})
                except (KeyError, TypeError, ValueError):
                    continue
    except OSError:
        pass
    return sorted(out, key=lambda c: c["detecte"])


def archiver(planning: dict) -> None:
    """Garde la dernière valeur connue de chaque jour : le site finit par effacer les jours passés."""
    a = stockage.lire_json(ARCHIVE, {}) or {}
    if not a:
        for c in changements():
            if paie.lire_texte(c["apres"])[0] != "inconnu":
                a[c["jour"].strftime("%d/%m/%Y")] = c["apres"]
    neuf = {k: v for k, v in planning.items() if paie.lire_texte(v)[0] != "inconnu"}
    if any(a.get(k) != v for k, v in neuf.items()):
        a.update(neuf)
        limite = date.today() - timedelta(days=800)
        a = {k: v for k, v in a.items() if _d(k) >= limite}
        stockage.ecrire_json(ARCHIVE, dict(sorted(a.items(), key=lambda kv: _d(kv[0]))))


class Contexte:
    def __init__(self, aujourdhui: date = None):
        self.auj = aujourdhui or date.today()
        self.regl = reglages.valeurs()
        self.changements = changements()
        self.etat = stockage.lire_json(ETAT, {}) or {}
        self.releves = maj_releves.charger()
        self.bulletins = mod_bulletins.charger()
        self.jours = {}
        self._charger_jours()
        self.derniere_pub = max((d for d, j in self.jours.items() if j.genre != "inconnu"), default=None)
        self.predicteur, self.detection = None, {}
        self._predire()

    # --- Journées connues ---------------------------------------------------

    def _charger_jours(self):
        valeurs, prevus, vu_le = {}, {}, {}
        for c in self.changements:
            if paie.lire_texte(c["avant"])[1]:
                prevus[c["jour"]] = c["avant"]
            if paie.lire_texte(c["apres"])[1]:
                prevus[c["jour"]] = c["apres"]
            valeurs[c["jour"]] = c["apres"]
            vu_le[c["jour"]] = c["detecte"].isoformat()
        for source in (stockage.lire_json(ARCHIVE, {}) or {}, self.etat):
            for k, v in source.items():
                try:
                    d = _d(k)
                except ValueError:
                    continue
                if paie.lire_texte(v)[0] != "inconnu" or d not in valeurs:
                    valeurs[d] = v
        for d, v in valeurs.items():
            self.jours[d] = paie.jour_planning(d, v, self.regl, prevus.get(d))

        editions = {m: (i.get("edition") or "") for m, i in (self.releves.get("mois") or {}).items()}
        for k, r in (self.releves.get("jours") or {}).items():
            d, edition = date.fromisoformat(k), editions.get(k[:7], "")
            j = paie.jour_releve(d, r)
            j.prevu_on = bool(r["prevu"])
            j.definitif = maj_releves.definitif(k[:7], edition)
            p = self.jours.get(d)
            if p is not None and p.genre != "inconnu":
                pareil = p.plages == j.plages
                if not j.definitif or (not pareil and vu_le.get(d, "") > _recule(edition, RETARD)):
                    # Le relevé n'a pas encore suivi les derniers changements : le planning a raison.
                    p.prevu_on = j.prevu_on
                    p.releve = "" if pareil or j.genre == p.genre == "repos" else (j.texte or "OFF")
                    continue
                j.codes += [c for c in p.codes if c not in j.codes]
            elif not j.definitif and d > self.auj:
                continue                           # jour à venir pas encore publié : le relevé n'en sait rien
            self.jours[d] = j

    # --- Prédiction ---------------------------------------------------------

    def _on_connus(self, depuis: date, jusque: date = None) -> list:
        """[(date, prévu travaillé)] en ignorant les congés, qui cassent la rotation."""
        out = []
        for d, j in self.jours.items():
            if d < depuis or (jusque and d > jusque) or j.genre in ("inconnu", "cp", "autre") or j.source == "prevision":
                continue
            out.append((d, j.genre != "repos" if j.prevu_on is None else j.prevu_on))
        return out

    def _predire(self):
        if not self.derniere_pub:
            return
        force = reglages.cycle_force()
        connus = self._on_connus(self.derniere_pub - timedelta(days=140))
        self.detection = cycle_predict.detecter(connus)
        if force:
            ancre, ligne = force
        elif self.detection.get("sur"):
            ancre, ligne = self.detection["ancre"], self.detection["ligne"]
        else:
            return
        vac = [(d, j.plages[0][0], j.plages[-1][1] - j.plages[0][0]) for d, j in self.jours.items()
               if j.genre == "travail" and j.plages and d >= self.derniere_pub - timedelta(days=400)]
        self.predicteur = cycle_predict.Predicteur(ancre, ligne, vac)
        for i in range(1, HORIZON + 1):
            d = self.derniere_pub + timedelta(i)
            on = self.predicteur.travaille(d)
            j = paie.Jour(d, "travail" if on else "repos", source="prevision")
            if on:
                j.plages = [self.predicteur.plage(d)]
                j.heures, j.nuit, j.dimanche, j.ferie = paie.compter(d, j.plages, self.regl["NUIT_DEBUT"],
                                                                     self.regl["NUIT_FIN"])
            self.jours[d] = j

    def reussite(self, jours: int = 84):
        """Part de jours ON/OFF que la rotation donne justes sur les dernières semaines connues."""
        if not self.predicteur:
            return None
        connus = self._on_connus(self.derniere_pub - timedelta(days=jours - 1), self.derniere_pub)
        if len(connus) < 21:
            return None
        return sum(self.predicteur.travaille(d) == on for d, on in connus) / len(connus)

    # --- Paie ---------------------------------------------------------------

    def cycle(self) -> tuple:
        return date.fromisoformat(self.regl["CYCLE_DEBUT"]), int(self.regl["CYCLE_SEMAINES"])

    def bareme(self, mois: str) -> dict:
        return {**reglages.bareme(mois), "NUIT_DEBUT": self.regl["NUIT_DEBUT"], "NUIT_FIN": self.regl["NUIT_FIN"]}

    def prochain_bulletin(self) -> str:
        """Le premier bulletin pas encore reçu, en partant du mois en cours."""
        m = paie.cle_mois(self.auj.year, self.auj.month)
        if m in self.bulletins or (self.auj.day >= 29 and self.bulletins == {}):
            return paie.cle_mois(*paie.mois_apres(self.auj.year, self.auj.month))
        return m

    def _paye(self, mois: str) -> float:
        """Salaire de base versé pour un mois, régularisations comprises."""
        return sum(l["e"] for k, b in self.bulletins.items() for l in b["lignes"]
                   if l["cle"] == "base" and (l["de"] == mois or (l["de"] is None and k == mois)))

    def rappel(self, bulletin: str) -> list:
        """Rattrapage à attendre quand un nouveau barème s'applique à des mois déjà payés (NAO rétroactives)."""
        dates = [p["depuis"] for p in reglages.periodes()]
        if not dates:
            return []
        touches, total = [], 0.0
        for mois in sorted(self.bulletins):
            if not (min(dates) <= mois < bulletin):
                continue
            neuf = self.bareme(mois)
            manque = paie.arrondi(neuf["TAUX_HORAIRE"] * neuf["HEURES_MOIS"]) - self._paye(mois)
            taux_paye = (self.bulletins[mois]["taux"] or neuf["TAUX_HORAIRE"])
            suivant = paie.cle_mois(*paie.mois_apres(int(mois[:4]), int(mois[5:])))
            if suivant in self.bulletins and suivant < bulletin:
                ecart = neuf["TAUX_HORAIRE"] - taux_paye
                for cle, coef in (("nuit", neuf["MAJ_NUIT"] / 100), ("dimanche", neuf["MAJ_DIMANCHE"] / 100),
                                  ("ferie", neuf["MAJ_FERIE"] / 100), ("hs", 1.25), ("hc", 1.0)):
                    q, e, u = paie._somme(self.bulletins, cle, mois)
                    if q and ecart > 0:
                        manque += paie.arrondi(q * neuf["TAUX_HORAIRE"] * coef) - e
                q, e, u = paie._somme(self.bulletins, "habillage", mois)
                if q and u and neuf["HABILLAGE"] > u:
                    manque += paie.arrondi(q * neuf["HABILLAGE"]) - e
            if manque >= 1:
                touches.append(mois)
                total += manque
        if not touches:
            return []
        noms = paie.nom_mois(touches[0]) if len(touches) == 1 else \
            f"{paie.nom_mois(touches[0])} à {paie.nom_mois(touches[-1])}"
        return [{"nom": "Rappel nouveau tarif", "detail": noms, "e": round(total, 2)}]

    def prevision(self, bulletin: str) -> dict:
        """Estimation complète d'un bulletin à venir ('AAAA-MM')."""
        pa, pm = int(bulletin[:4]), int(bulletin[5:])
        a, m = paie.mois_avant(pa, pm)
        v = paie.variables(self.jours, a, m, self.regl["SOLIDARITE"])
        if not v["connus"] and not v["prevus"]:
            return {}
        debut, semaines = self.cycle()
        cyc = paie.cycles_du_mois(self.jours, a, m, debut, semaines)
        r = paie.bulletin(v, cyc, self.bareme(v["mois"]), self.bareme(bulletin), pm,
                          self.regl["TREIZIEME"], self.rappel(bulletin) if bulletin == self.prochain_bulletin() else None)
        r.update(bulletin=bulletin, mois=v["mois"], variables=v)
        return r

    def controles(self) -> list:
        """Contrôle de tous les mois payés dont on connaît les heures, du plus récent au plus ancien."""
        debut, semaines = self.cycle()
        out = []
        for k in sorted(self.bulletins, reverse=True):
            a, m = paie.mois_avant(int(k[:4]), int(k[5:]))
            c = paie.controler(self.bulletins, self.jours, paie.cle_mois(a, m), self.bareme, debut, semaines)
            if c:
                out.append(c)
        return out

    def suggestions(self) -> dict:
        """Barème lu sur les derniers bulletins, pour remplir les réglages en un clic."""
        if not self.bulletins:
            return {}
        k = max(self.bulletins)
        b = self.bulletins[k]
        s = {"mois": k, "valeurs": {}}
        v = s["valeurs"]
        if b["taux"]:
            v["TAUX_HORAIRE"] = b["taux"]
        coefs = {c["v"]: c["taux"] for c in reglages.PAR_CLE["COEF"]["choix"]}
        proches = [c for c in (f"E{b['coef']}", f"M{b['coef']}") if c in coefs]
        if proches and b["taux"]:
            v["COEF"] = min(proches, key=lambda c: abs(coefs[c] - b["taux"]))
        v["MUTUELLE"], v["MUTUELLE_PATRON"] = b["mutuelle"], b["mutuelle_patron"]
        if b["prevoyance"]:
            v["PREVOYANCE"] = b["prevoyance"]
        v["IMPOT"] = b["impot_taux"]
        lignes = {l["cle"]: l for l in b["lignes"]}
        nb = (lignes.get("panier") or {}).get("q")
        for cle, l in (("PANIER", "panier"), ("HABILLAGE", "habillage")):
            if lignes.get(l) and lignes[l]["u"]:
                v[cle] = lignes[l]["u"]
        if nb and lignes.get("transport"):
            v["TRANSPORT"] = round(lignes["transport"]["e"] / nb, 2)
        for kk in sorted(self.bulletins, reverse=True)[:14]:
            L = {l["cle"]: l for l in self.bulletins[kk]["lignes"]}
            if "ppi" in L and "PPI" not in v and self.bulletins[kk]["taux"]:
                base = paie.arrondi(self.bulletins[kk]["taux"] * self.regl["HEURES_MOIS"])
                part = L["ppi"]["e"] / base * 100
                v["PPI"] = 25.0 if 24 <= part <= 25.5 else round(part, 1)
            if "cp_paiement" in L and "CP_JOUR" not in v and L["cp_paiement"]["q"]:
                v["CP_JOUR"] = round(L["cp_paiement"]["e"] / L["cp_paiement"]["q"], 4)
        # Prime de décalage : le tarif le plus fréquent. Diviser le dernier montant par le
        # nombre de codes donnerait un faux tarif (et cacherait l'oubli) si la paie en a raté une.
        tarifs = Counter()
        for b in self.bulletins.values():
            for l in b["lignes"]:
                if l["cle"] == "decalage" and l["de"]:
                    n = len(paie.variables(self.jours, *map(int, l["de"].split("-")))["decalages"])
                    if n:
                        tarifs[round(l["e"] / n, 2)] += 1
        if tarifs:
            v["PRIME_DECALAGE"] = max(tarifs.items(), key=lambda t: (t[1], t[0]))[0]
        actuel = {**self.regl, **self.bareme(k)}
        s["differences"] = {c: x for c, x in v.items() if actuel.get(c) != x}
        return s
