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
DEVIAZIONE_VOTO_TITOLARE = 0.45  # variabilità del voto non spiegata da gol, assist e risultato
DEVIAZIONE_VOTO_SUBENTRATO = 0.25
VOTO_SUBENTRATO = 6.0
PESO_PARTITA_SUBENTRATO = 0.5  # chi entra a partita in corso risente meno del risultato
QUOTA_MASSIMA_GOL = 0.9  # nessun giocatore segna (o fa assist) su più del 90% dei gol della squadra

# Come si muove il voto in pagella (senza bonus) in base a quello che succede in partita.
VOTO_PRIMO_GOL = 1.0
VOTO_ALTRI_GOL = 0.5
VOTO_ASSIST = 0.3
VOTO_ESPULSIONE = -1.5
VOTO_AUTOGOL = -0.5
VOTO_VITTORIA = 0.2  # e -0,2 per la sconfitta
VOTO_GOL_SQUADRA = {"P": 0.0, "D": 0.0, "C": 0.05, "A": 0.1}  # per ogni gol della squadra, fino a 3
VOTO_PORTA_INVIOLATA = {"P": 0.3, "D": 0.2, "C": 0.05, "A": 0.0}
VOTO_GOL_SUBITO_OLTRE_IL_PRIMO = {"P": -0.5, "D": -0.2, "C": -0.05, "A": 0.0}

# Rigori contro: circa uno ogni 8 partite, e i portieri ne parano circa uno su cinque.
P_RIGORE_CONTRO = 0.12
P_RIGORE_PARATO = 0.2


def _effetto_partita(ruolo: str, fatti: np.ndarray, subiti: np.ndarray) -> np.ndarray:
    """Spostamento del voto dovuto al risultato della squadra."""
    effetto = VOTO_VITTORIA * np.sign(fatti - subiti)
    effetto = effetto + VOTO_GOL_SQUADRA[ruolo] * np.minimum(fatti, 3)
    effetto = effetto + np.where(subiti == 0, VOTO_PORTA_INVIOLATA[ruolo], 0.0)
    effetto = effetto + VOTO_GOL_SUBITO_OLTRE_IL_PRIMO[ruolo] * np.maximum(subiti - 1, 0)
    return effetto


def _effetto_personale(gol: np.ndarray, assist: np.ndarray, rosso: np.ndarray, autogol: np.ndarray) -> np.ndarray:
    """Spostamento del voto dovuto a quello che fa il giocatore."""
    return (
        VOTO_PRIMO_GOL * np.minimum(gol, 1)
        + VOTO_ALTRI_GOL * np.maximum(gol - 1, 0)
        + VOTO_ASSIST * assist
        + VOTO_ESPULSIONE * rosso
        + VOTO_AUTOGOL * autogol
    )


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
    # Partita "di riferimento" contro un avversario medio, in campo neutro: è la partita tipica in cui il
    # giocatore ha preso la sua media voto. Gli effetti sul voto si misurano rispetto a questa, così una
    # partita facile alza il voto atteso e una difficile lo abbassa.
    riferimento = {
        c: (rng.poisson(s.gol_fatti_base, n), rng.poisson(s.gol_subiti_base, n)) for c, s in modello.squadre.items()
    }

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

    media_gol = float(np.mean([s.gol_fatti_base for s in modello.squadre.values()])) if modello.squadre else 1.35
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
        tit = titolare[i]
        # Gol e assist del giocatore vengono dai gol della squadra nella stessa simulazione: ogni gol della
        # squadra è suo (o ha il suo assist) con probabilità pari alla sua quota dei gol attesi. Così non
        # segna mai più gol della squadra, e quando la squadra segna tanto è più facile che abbia segnato lui.
        # In media i gol restano quelli attesi (un Poisson "diradato" è ancora un Poisson).
        attesi_squadra = modello.squadre[chiave].gol_attesi
        quota = np.where(tit, g.minuti_da_titolare, MINUTI_DA_SUBENTRATO) / 90
        gol = rng.binomial(fatti, np.minimum(QUOTA_MASSIMA_GOL, g.gol_90 * quota / attesi_squadra))
        assist = rng.binomial(fatti, np.minimum(QUOTA_MASSIMA_GOL, g.assist_90 * quota / attesi_squadra))
        giallo = rng.random(n) < g.gialli_90 * quota
        rosso = rng.random(n) < g.rossi_90 * quota
        autogol = rng.poisson(g.autogol_90 * quota)

        # Stessi eventi nella partita di riferimento, per sapere quanto valgono in media.
        rif_fatti, rif_subiti = riferimento[chiave]
        rif_quota = np.where(tit, g.minuti_da_titolare, MINUTI_DA_SUBENTRATO) / 90
        rif_personale = _effetto_personale(
            rng.poisson(g.gol_90_base * rif_quota), rng.poisson(g.assist_90_base * rif_quota),
            rng.random(n) < g.rossi_90 * rif_quota, rng.poisson(g.autogol_90 * rif_quota),
        )
        rif_partita = _effetto_partita(r, rif_fatti, rif_subiti).mean()

        personale = _effetto_personale(gol, assist, rosso, autogol)
        for gruppo in (tit, ~tit):  # titolari e subentrati hanno medie diverse
            if gruppo.any():
                personale = np.where(gruppo, personale - rif_personale[gruppo].mean(), personale)
        partita = (_effetto_partita(r, fatti, subiti) - rif_partita) * np.where(tit, 1.0, PESO_PARTITA_SUBENTRATO)

        base = np.where(tit, g.voto_medio, VOTO_SUBENTRATO)
        rumore = rng.normal(0, 1, n) * np.where(tit, DEVIAZIONE_VOTO_TITOLARE, DEVIAZIONE_VOTO_SUBENTRATO)
        v = np.clip(np.round((base + rumore + personale + partita) * 2) / 2, 3.0, 9.0)

        fv = (
            v
            + regole.bonus_gol[r] * gol
            + regole.bonus_assist * assist
            + regole.malus_ammonizione * (giallo & ~rosso)
            + regole.malus_espulsione * rosso
            + regole.malus_autogol * autogol
        )
        if r == "P":
            # Più l'avversario attacca, più rigori ci si aspetta contro.
            forza_avversario = modello.squadre[avversario].gol_attesi / media_gol
            rigore_parato = tit & (rng.random(n) < P_RIGORE_CONTRO * forza_avversario * P_RIGORE_PARATO)
            fv = (
                fv
                + regole.malus_gol_subito * subiti
                + regole.bonus_porta_inviolata * ((subiti == 0) & tit)
                + regole.bonus_rigore_parato * rigore_parato
            )

        voto[i] = np.where(ha_voto[i], v, 0.0)
        fantavoto[i] = np.where(ha_voto[i], fv, 0.0)
        gol_giocatore[i] = np.where(ha_voto[i], gol, 0)
        assist_giocatore[i] = np.where(ha_voto[i], assist, 0)
        porta_inviolata[i] = ha_voto[i] & tit & (subiti == 0)

    return Mondo(titolare, ha_voto, voto, fantavoto, gol_giocatore, assist_giocatore, porta_inviolata)
