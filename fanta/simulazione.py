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
from fanta.taratura import TARATURA

# Titolari e subentrati, dai voti ufficiali uniti alle partite FotMob delle stesse stagioni (fanta/taratura.json):
# - un titolare resta senza voto solo nello 0,4% dei casi (infortunio nei primi minuti, ecc.);
# - chi entra dalla panchina e prende voto ha 5,9 senza eventi personali, risente del risultato la metà dei titolari e
#   fa circa 2,4 volte i gol, 2,2 volte gli assist e 3 volte i cartellini che farebbe in MINUTI_DA_SUBENTRATO al ritmo
#   da titolare: gioca in media 27 minuti, i finali di partita hanno più gol e chi entra negli ultimi minuti prende voto
#   soprattutto se fa qualcosa.
P_SENZA_VOTO_DA_TITOLARE = TARATURA.titolari_senza_voto
VOTO_SUBENTRATO = TARATURA.voto_subentrato
DEVIAZIONE_VOTO_SUBENTRATO = TARATURA.deviazione_subentrato
PESO_PARTITA_SUBENTRATO = TARATURA.peso_risultato_subentrato
FATTORI_SUBENTRATO = TARATURA.fattori_subentrato
QUOTA_MASSIMA_GOL = 0.9  # nessun giocatore segna (o fa assist) su più del 90% dei gol della squadra

# Di quanto si muove il voto in pagella (senza bonus) per quello che succede in partita, per ruolo, e quanto varia per
# tutto il resto: stimati sui voti ufficiali delle stagioni passate (fanta/taratura.json). Per esempio il primo gol
# vale circa un punto di voto, l'assist mezzo punto, la porta inviolata 0,14 al portiere e 0,2 ai difensori.
EFFETTI_VOTO = TARATURA.effetti
DEVIAZIONE_VOTO_TITOLARE = TARATURA.deviazione_voto

# Rigori contro (circa uno ogni 6 partite) e quota parata dai portieri (circa uno su 6), dalle stagioni passate.
P_RIGORE_CONTRO = TARATURA.rigori_a_partita
P_RIGORE_PARATO = TARATURA.rigori_parati


def _effetto_partita(ruolo: str, fatti: np.ndarray, subiti: np.ndarray) -> np.ndarray:
    """Spostamento del voto dovuto al risultato della squadra."""
    e = EFFETTI_VOTO[ruolo]
    return (
        e["vittoria"] * (fatti > subiti)
        + e["sconfitta"] * (fatti < subiti)
        + e["gol_squadra"] * np.minimum(fatti, 3)
        + e["porta_inviolata"] * (subiti == 0)
        + e["gol_subiti_oltre_primo"] * np.maximum(subiti - 1, 0)
    )


def _effetto_personale(
    ruolo: str,
    gol: np.ndarray,
    assist: np.ndarray,
    giallo: np.ndarray,
    rosso: np.ndarray,
    autogol: np.ndarray,
    parato: np.ndarray,
) -> np.ndarray:
    """Spostamento del voto dovuto a quello che fa il giocatore."""
    e = EFFETTI_VOTO[ruolo]
    return (
        e["primo_gol"] * np.minimum(gol, 1)
        + e["altri_gol"] * np.maximum(gol - 1, 0)
        + e["assist"] * assist
        + e["ammonizione"] * (giallo & ~rosso)
        + e["espulsione"] * rosso
        + e["autogol"] * autogol
        + e["rigore_parato"] * parato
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
    giallo: np.ndarray | None = None  # bool: ammonito (senza espulsione), solo dove ha voto
    rosso: np.ndarray | None = None  # bool: espulso, solo dove ha voto

    @property
    def n(self) -> int:
        return self.titolare.shape[1]

    def prime(self, n: int) -> "Mondo":
        """Le prime `n` simulazioni (sono indipendenti tra loro: sono un campione più piccolo della stessa giornata)."""
        taglia = lambda a: None if a is None else a[:, :n]  # noqa: E731
        return Mondo(*(taglia(getattr(self, campo)) for campo in self.__dataclass_fields__))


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
    ammonito = np.zeros((k, n), dtype=bool)
    espulso = np.zeros((k, n), dtype=bool)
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
        q_gol, q_assist, q_cartellini = (
            quota * np.where(tit, 1.0, FATTORI_SUBENTRATO[evento]) for evento in ("gol", "assist", "cartellini")
        )
        gol = rng.binomial(fatti, np.minimum(QUOTA_MASSIMA_GOL, g.gol_90 * q_gol / attesi_squadra))
        assist = rng.binomial(fatti, np.minimum(QUOTA_MASSIMA_GOL, g.assist_90 * q_assist / attesi_squadra))
        giallo = rng.random(n) < g.gialli_90 * q_cartellini
        rosso = rng.random(n) < g.rossi_90 * q_cartellini
        autogol = rng.poisson(g.autogol_90 * quota)
        nessuno = np.zeros(n, dtype=bool)
        parato = rif_parato = nessuno
        if r == "P":
            # Rigori parati, solo da titolare: più l'avversario attacca, più rigori contro.
            forza_avversario = modello.squadre[avversario].gol_attesi / media_gol
            parato = tit & (rng.random(n) < P_RIGORE_CONTRO * forza_avversario * P_RIGORE_PARATO)
            rif_parato = rng.random(n) < P_RIGORE_CONTRO * P_RIGORE_PARATO

        # Stessi eventi da titolare nella partita di riferimento, per sapere quanto valgono in media.
        rif_fatti, rif_subiti = riferimento[chiave]
        q_rif = g.minuti_da_titolare / 90
        rif_personale = _effetto_personale(
            r, rng.poisson(g.gol_90_base * q_rif, n), rng.poisson(g.assist_90_base * q_rif, n),
            rng.random(n) < g.gialli_90 * q_rif, rng.random(n) < g.rossi_90 * q_rif,
            rng.poisson(g.autogol_90 * q_rif, n), rif_parato,
        )
        rif_partita = _effetto_partita(r, rif_fatti, rif_subiti).mean()

        # Il titolare parte dalla sua media voto, che contiene già i suoi gol e assist abituali: conta lo scarto dalla
        # partita di riferimento. Il subentrato parte dal voto senza eventi personali, quindi contano tutti.
        personale = _effetto_personale(r, gol, assist, giallo, rosso, autogol, parato)
        personale = np.where(tit, personale - rif_personale.mean(), personale)
        partita = (_effetto_partita(r, fatti, subiti) - rif_partita) * np.where(tit, 1.0, PESO_PARTITA_SUBENTRATO)

        base = np.where(tit, g.voto_medio, VOTO_SUBENTRATO)
        rumore = rng.normal(0, 1, n) * np.where(tit, DEVIAZIONE_VOTO_TITOLARE[r], DEVIAZIONE_VOTO_SUBENTRATO)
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
            fv = (
                fv
                + regole.malus_gol_subito * subiti
                + regole.bonus_porta_inviolata * ((subiti == 0) & tit)
                + regole.bonus_rigore_parato * parato
            )

        voto[i] = np.where(ha_voto[i], v, 0.0)
        fantavoto[i] = np.where(ha_voto[i], fv, 0.0)
        gol_giocatore[i] = np.where(ha_voto[i], gol, 0)
        assist_giocatore[i] = np.where(ha_voto[i], assist, 0)
        porta_inviolata[i] = ha_voto[i] & tit & (subiti == 0)
        ammonito[i] = ha_voto[i] & giallo & ~rosso
        espulso[i] = ha_voto[i] & rosso

    return Mondo(titolare, ha_voto, voto, fantavoto, gol_giocatore, assist_giocatore, porta_inviolata, ammonito, espulso)
