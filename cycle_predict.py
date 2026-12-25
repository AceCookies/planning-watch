#!/usr/bin/env python3
"""
cycle_predict.py — Prédit les jours travaillés avec la rotation de 8 semaines.

La grille de roulement a 8 lignes ; chaque semaine on passe à la suivante.
Ta ligne est retrouvée toute seule en comparant les 8 possibilités à ton
planning connu : la bonne ressort largement devant les autres.
"""

from collections import defaultdict
from datetime import date, timedelta
from statistics import median

# True = travaillé. Ordre : lun mar mer jeu ven sam dim
GRILLE = {
    1: [False, False, True,  True,  True,  True,  False],
    2: [False, True,  True,  True,  False, True,  True],
    3: [False, True,  True,  True,  True,  False, False],
    4: [True,  True,  False, False, True,  True,  True],
    5: [False, True,  True,  True,  True,  False, False],
    6: [True,  True,  False, False, True,  True,  True],
    7: [True,  False, True,  True,  True,  False, False],
    8: [True,  False, False, True,  True,  True,  True],
}

# Deux semaines du matin, deux semaines d'après-midi
CRENEAU_LIGNE = {1: "matin", 2: "matin", 3: "aprem", 4: "aprem",
                 5: "matin", 6: "matin", 7: "aprem", 8: "aprem"}

# Horaires types (début, durée en minutes) par jour de semaine, faute de mieux
HORAIRES = {
    "matin": [(210, 450), (210, 420), (240, 450), (210, 450), (300, 450), (210, 480), (240, 510)],
    "aprem": [(840, 510), (870, 480), (870, 480), (840, 480), (870, 480), (750, 570), (870, 510)],
}
MIDI = 11 * 60          # un poste qui commence avant 11 h est un poste du matin


def lundi(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _ligne(d: date, ancre: date, ligne: int) -> int:
    return (ligne - 1 + (lundi(d) - ancre).days // 7) % 8 + 1


def detecter(jours: list) -> dict:
    """
    jours : [(date, travaillé_prévu: bool)]. Renvoie la meilleure ligne pour la
    semaine du dernier jour connu, avec son taux de réussite.
    """
    if len(jours) < 21:
        return {}
    ancre = lundi(max(d for d, _ in jours))
    scores = []
    for l in range(1, 9):
        bons = sum(GRILLE[_ligne(d, ancre, l)][d.weekday()] == on for d, on in jours)
        scores.append((bons / len(jours), l))
    scores.sort(reverse=True)
    (s1, l1), (s2, _) = scores[0], scores[1]
    return {"ancre": ancre, "ligne": l1, "score": s1, "second": s2, "sur": s1 >= 0.7 and s1 - s2 >= 0.08}


class Predicteur:
    """Prédit ON/OFF et l'horaire probable d'un jour."""

    def __init__(self, ancre: date, ligne: int, vacations: list = None):
        """vacations : [(date, début_min, durée_min)] déjà connues, pour coller à tes horaires."""
        self.ancre, self.n = ancre, ligne
        self.creneaux = dict(CRENEAU_LIGNE)
        self.horaires = {k: list(v) for k, v in HORAIRES.items()}
        if vacations:
            self._apprendre(vacations)

    def _apprendre(self, vacations):
        par_ligne = defaultdict(list)
        for d, deb, _ in vacations:
            par_ligne[self.ligne(d)].append(deb < MIDI)
        for l, matins in par_ligne.items():
            if len(matins) >= 4:
                self.creneaux[l] = "matin" if sum(matins) * 2 > len(matins) else "aprem"
        cases = defaultdict(list)
        for d, deb, duree in vacations:
            c = "matin" if deb < MIDI else "aprem"
            if c == self.creneaux[self.ligne(d)]:
                cases[(c, d.weekday())].append((deb, duree))
        for (c, js), v in cases.items():
            if len(v) >= 4:
                rond = lambda x: int(round(median(x) / 30) * 30)
                self.horaires[c][js] = (rond([a for a, _ in v]), rond([b for _, b in v]))

    def ligne(self, d: date) -> int:
        return _ligne(d, self.ancre, self.n)

    def travaille(self, d: date) -> bool:
        return GRILLE[self.ligne(d)][d.weekday()]

    def creneau(self, d: date) -> str:
        return self.creneaux[self.ligne(d)]

    def plage(self, d: date) -> tuple:
        deb, duree = self.horaires[self.creneau(d)][d.weekday()]
        return deb, deb + duree
