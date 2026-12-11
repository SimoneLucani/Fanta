"""Simulazione Monte Carlo della giornata.

Si simulano molte "giornate possibili". In ognuna si estraggono i gol di ogni squadra,
chi parte titolare, chi entra dalla panchina, gol, assist, cartellini e voti di ogni
giocatore della rosa. Le formazioni vengono poi valutate tutte sulle stesse giornate
simulate, così il confronto tra due formazioni è equo.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fanta.config import Regole
from fanta.modello import MINUTI_DA_SUBENTRATO, ModelloGiornata
from fanta.nomi import chiave_squadra

P_SENZA_VOTO_DA_TITOLARE = 0.02  # infortunio nei primi minuti, ecc.
DEVIAZIONE_VOTO_TITOLARE = 0.5
DEVIAZIONE_VOTO_SUBENTRATO = 0.25
VOTO_SUBENTRATO = 6.0


@dataclass
class Mondo:
    """Esito simulato per ogni giocatore (righe) in ogni simulazione (colonne)."""

    titolare: np.ndarray  # bool
    ha_voto: np.ndarray  # bool
    voto: np.ndarray  # voto senza bonus (0 dove non ha voto)
    fantavoto: np.ndarray  # voto con bonus e malus (0 dove non ha voto)
    gol: np.ndarray | None = None  # gol segnati (0 dove non ha voto)
    assist: np.ndarray | None = None  # assist (0 dove non ha voto)
    porta_inviolata: np.ndarray | None = None  # bool: titolare a voto e la sua squadra non subisce gol

    @property
    def n(self) -> int:
        return self.titolare.shape[1]


def simula(modello: ModelloGiornata, regole: Regole, n: int = 5000, seme: int | None = 42) -> Mondo:
    rng = np.random.default_rng(seme)
    giocatori = modello.giocatori
    k = len(giocatori)

    # Gol segnati da ogni squadra in ogni simulazione.
    gol_squadra = {c: rng.poisson(s.gol_attesi, n) for c, s in modello.squadre.items()}

    # Chi parte titolare: indipendenti, tranne i ballottaggi (ne parte uno solo).
    titolare = np.zeros((k, n), dtype=bool)
    in_ballottaggio = set()
    for gruppo in modello.gruppi_ballottaggio:
        u = rng.random(n)
        # Un solo numero casuale per ballottaggio: il primo parte se u < p1, il secondo se p1 <= u < p1+p2, ...
        inizio = 0.0
        for indice, prob in gruppo:
            titolare[indice] = (u >= inizio) & (u < inizio + prob)
            inizio += prob
            in_ballottaggio.add(indice)
    for i, g in enumerate(giocatori):
        if i not in in_ballottaggio:
            titolare[i] = rng.random(n) < g.p_titolare

    subentra = ~titolare & (rng.random((k, n)) < np.array([[g.p_subentra] for g in giocatori]))
    ha_voto = (titolare & (rng.random((k, n)) >= P_SENZA_VOTO_DA_TITOLARE)) | subentra

    voto = np.zeros((k, n))
    fantavoto = np.zeros((k, n))
    gol_giocatore = np.zeros((k, n), dtype=int)
    assist_giocatore = np.zeros((k, n), dtype=int)
    porta_inviolata = np.zeros((k, n), dtype=bool)
    for i, g in enumerate(giocatori):
        r = g.rosa.ruolo
        chiave = chiave_squadra(g.squadra_sos) if g.squadra_sos else None
        if chiave is None or chiave not in modello.squadre:
            continue
        avversario = chiave_squadra(g.avversario)
        fatti = gol_squadra[chiave]
        subiti = gol_squadra[avversario]
        # Fattore che lega i gol del giocatore a quelli della squadra nella stessa simulazione.
        scala = fatti / modello.squadre[chiave].gol_attesi

        minuti = np.where(titolare[i], g.minuti_da_titolare, MINUTI_DA_SUBENTRATO)
        quota = minuti / 90
        gol = rng.poisson(g.gol_90 * quota * scala)
        assist = rng.poisson(g.assist_90 * quota * scala)
        giallo = rng.random(n) < g.gialli_90 * quota
        rosso = rng.random(n) < g.rossi_90 * quota

        base = np.where(titolare[i], g.voto_medio, VOTO_SUBENTRATO)
        rumore = rng.normal(0, 1, n) * np.where(titolare[i], DEVIAZIONE_VOTO_TITOLARE, DEVIAZIONE_VOTO_SUBENTRATO)
        # Chi segna prende un voto più alto. L'effetto è centrato sulla media, così il voto medio
        # resta quello del giocatore (la Media Voto di Leghe contiene già i voti delle partite con gol).
        effetto = 0.75 * gol + 0.25 * assist - 1.0 * rosso
        for gruppo in (titolare[i], ~titolare[i]):
            if gruppo.any():
                effetto = np.where(gruppo, effetto - effetto[gruppo].mean(), effetto)
        v = base + rumore + effetto
        if r in ("P", "D"):
            peso = 0.5 if r == "P" else 0.25
            effetto = np.where(subiti == 0, 0.25, 0.0) - peso * np.maximum(subiti - 1, 0)
            # Centrato sulla media: sposta il voto in base alla partita senza cambiare il voto medio del giocatore.
            v += effetto - effetto.mean()
        v = np.clip(np.round(v * 2) / 2, 3.0, 9.0)

        fv = (
            v
            + regole.bonus_gol[r] * gol
            + regole.bonus_assist * assist
            + regole.malus_ammonizione * (giallo & ~rosso)
            + regole.malus_espulsione * rosso
        )
        if r == "P":
            fv = fv + regole.malus_gol_subito * subiti + regole.bonus_porta_inviolata * ((subiti == 0) & titolare[i])

        voto[i] = np.where(ha_voto[i], v, 0.0)
        fantavoto[i] = np.where(ha_voto[i], fv, 0.0)
        gol_giocatore[i] = np.where(ha_voto[i], gol, 0)
        assist_giocatore[i] = np.where(ha_voto[i], assist, 0)
        porta_inviolata[i] = ha_voto[i] & titolare[i] & (subiti == 0)

    return Mondo(titolare, ha_voto, voto, fantavoto, gol_giocatore, assist_giocatore, porta_inviolata)
