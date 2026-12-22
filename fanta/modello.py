"""Stima, per ogni giocatore della rosa, i parametri della sua prossima partita.

Combina:
- la probabilità di partire titolare (SOS Fanta, incrociata con formazioni e indisponibili di FotMob);
- quanto rende il giocatore quando gioca: Media Voto e Fanta Media di Leghe, gol attesi (xG),
  assist attesi (xA), cartellini e rating da FotMob;
- la partita: forza dell'avversario e campo (casa o trasferta).

Ogni media è "ristretta" verso un valore di partenza: chi ha giocato poco viene stimato vicino
alla media del ruolo, chi ha giocato tanto vicino ai suoi numeri.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import math

from fanta.affidabilita import Affidabilita, fascia
from fanta.config import GiocatoreRosa, Regole
from fanta.fonti import formazioni as fm
from fanta.fonti.fotmob import StatGiocatore, StatsStagione
from fanta.fonti.quote import QuoteGiocatore, QuotePartita
from fanta.fonti.sosfanta import DUBBIO, INDISPONIBILE, Partita, Probabili
from fanta.nomi import abbina, chiave_squadra, punteggio_migliore
from fanta.taratura import TARATURA

if TYPE_CHECKING:
    from fanta.tattica import AnalisiGiornata

# --- Tassi per 90 minuti ---------------------------------------------------------------
# Valori tipici per ruolo, usati quando un giocatore ha pochi minuti.
# Gol e assist dai voti delle stagioni passate (fanta/taratura.json, sezione "bonus").
MEDIA_GOL_90 = TARATURA.media_gol_90
MEDIA_ASSIST_90 = TARATURA.media_assist_90
MEDIA_GIALLI_90 = {"P": 0.04, "D": 0.22, "C": 0.20, "A": 0.13}
MEDIA_ROSSI_90 = {"P": 0.004, "D": 0.012, "C": 0.010, "A": 0.006}
MEDIA_AUTOGOL_90 = {"P": 0.004, "D": 0.010, "C": 0.003, "A": 0.002}
MINUTI_PESO_MEDIA = 450  # minuti "fittizi" di media di ruolo aggiunti ai dati reali

# Gol e assist futuri si prevedono meglio dalle occasioni (xG, xA) che dai gol già fatti, che sono pochi
# e molto legati al caso. Si usa un misto, con più peso alle occasioni. Anche la stagione precedente (stesse partite
# di FotMob, per id del giocatore) entra nella stima con PESO_STAGIONE_PRECEDENTE dei suoi minuti. Pesi tarati sui
# voti 2021-25 (strumenti/taratura.py, sezione "bonus" di taratura.json).
PESO_XG = TARATURA.peso_xg
PESO_XA = TARATURA.peso_xa
PESO_STAGIONE_PRECEDENTE = TARATURA.peso_stagione_precedente

# --- Minuti -------------------------------------------------------------------------------
MINUTI_DA_TITOLARE = {"P": 90, "D": 84, "C": 78, "A": 74}
MINUTI_DA_SUBENTRATO = 20

# --- Forza delle squadre ----------------------------------------------------------------------
# Gol segnati in casa e in trasferta rispetto alla media (risultati delle stagioni passate: circa +8% e -8%).
FATTORE_CASA = TARATURA.fattore_casa
FATTORE_TRASFERTA = TARATURA.fattore_trasferta
PARTITE_PESO_MEDIA_SQUADRA = 5  # restringe la forza delle squadre verso la media a inizio stagione
PESO_XG_SQUADRA = 0.5  # gol fatti/subiti e xG fatti/subiti contano metà ciascuno

# --- Voto medio ---------------------------------------------------------------------------------
# La Media Voto di Leghe su 12-13 partite è in buona parte caso (un voto singolo varia di circa ±0,6),
# quindi la si avvicina a una stima di partenza: la media del ruolo corretta con il rating FotMob.
# Medie di ruolo, peso del rating e scarto del rating medio di ogni ruolo vengono dalle stagioni passate
# (fanta/taratura.json): per esempio i difensori prendono in media 5,9 e i portieri hanno su FotMob rating
# più bassi degli altri ruoli, senza che questo voglia dire voti più bassi.
VOTO_MEDIO_TITOLARE = 6.0
MEDIA_VOTO_RUOLO = TARATURA.media_voto
PARTITE_PESO_VOTO = 18  # con 12 partite la Media Voto di Leghe pesa il 40% (verificato sui dati: 12-18 è il meglio)
PESO_RATING = TARATURA.peso_rating  # per ruolo: di quanto si sposta il voto di partenza per ogni punto di rating
SCARTO_RATING = TARATURA.scarto_rating  # rating medio del ruolo rispetto a quello di tutti i giocatori
PARTITE_PESO_RATING = 3

# --- Bonus medio ----------------------------------------------------------------------------------
# Il bonus a partita (Fanta Media - Media Voto di Leghe) si combina con quello atteso dalle occasioni
# (xG, xA): il dato di Leghe pesa n / (n + PARTITE_PESO_BONUS). Sui voti 2021-25 la Fanta Media, che conta i gol
# già fatti, aggiunge poco alle occasioni: con 15 partite pesa circa il 13%.
PARTITE_PESO_BONUS = TARATURA.partite_peso_bonus
SCALA_BONUS_MIN, SCALA_BONUS_MAX = 0.4, 2.5

# --- Quote dei bookmaker ----------------------------------------------------------------------------
# Quando ci sono, gol, assist e gol attesi delle squadre vengono soprattutto dalle quote. Per i gol delle squadre,
# sulle stagioni 2024-25 e 2025-26 il miscuglio di quote e modello tattico fa meglio di ciascuno dei due da solo,
# con 0,8-0,9 alle quote (strumenti/tattica.py --quote).
# Per gol e assist dei giocatori, sulle giornate 15 e 16 del 2026-27 (19 partite, 356 titolari quotati) le quote non
# hanno fatto meglio del modello: il peso migliore era 0,25 per i gol e 0 per gli assist, ma con un'incertezza larga
# (strumenti/peso_quote.py). Il 50% sta a metà tra quel risultato e il 75% di prima, finché ci sono più giornate.
PESO_QUOTE_GIOCATORI = 0.5
PESO_QUOTE_SQUADRE = 0.8
QUOTA_GOL_CON_ASSIST = TARATURA.assist_per_gol  # circa 6 gol su 10 hanno un assist valido al fantacalcio
PARTECIPAZIONE_NON_TITOLARE = 0.3  # probabilità di entrare per chi non parte titolare
MARGINE_MINIMO = 0.95  # le quote dei giocatori hanno sempre almeno questo margine da togliere

# Probabilità di prendere voto partendo dalla panchina.
P_SUBENTRA_PORTIERE = 0.02
P_SUBENTRA_IN_DUBBIO = 0.12
P_SUBENTRA_NON_ELENCATO = 0.05
P_SUBENTRA_BALLOTTAGGIO = 0.45  # chi perde un ballottaggio di solito entra comunque a partita in corso
P_TITOLARE_IN_DUBBIO = 0.15
P_TITOLARE_NON_ELENCATO = 0.02

# --- Formazioni FotMob ------------------------------------------------------------------------------
# Quello che dice FotMob sposta la probabilità di SOS Fanta (già corretta con l'affidabilità) di tanto, in log-odds.
# La formazione ufficiale invece è una certezza. Gli spostamenti sono prudenti e scelti a mano, perché le probabili di
# FotMob delle giornate passate non si possono recuperare: SOS Fanta e FotMob leggono in gran parte le stesse notizie,
# quindi quando sono d'accordo non si aggiunge quasi niente. Giornata dopo giornata li correggono i conteggi per
# combinazione (fascia di SOS Fanta e stato FotMob, `Affidabilita.incroci`), come le percentuali di SOS Fanta.
SPOSTAMENTO_FOTMOB = {
    fm.TITOLARE_PROBABILE: 0.5,  # 75% → 83%
    fm.FUORI_PROBABILE: -0.5,  # 75% → 65%
    fm.IN_DUBBIO: -0.5,
    fm.INFORTUNATO: -1.5,  # 75% → 40%
    fm.SQUALIFICATO: -3.0,  # 75% → 13%
    fm.IN_NAZIONALE: -3.0,
}


@dataclass
class ParametriGiocatore:
    rosa: GiocatoreRosa
    partita: Partita | None = None
    squadra_sos: str | None = None  # nome della squadra come lo scrive SOS Fanta
    in_casa: bool = False
    stato_sos: str = "non trovato"
    p_titolare: float = 0.0
    p_subentra: float = 0.0
    gol_90: float = 0.0  # in questa partita (avversario e campo compresi)
    assist_90: float = 0.0
    gol_90_base: float = 0.0  # contro un avversario medio, in campo neutro
    assist_90_base: float = 0.0
    gialli_90: float = 0.0
    rossi_90: float = 0.0
    autogol_90: float = 0.0
    voto_medio: float = VOTO_MEDIO_TITOLARE  # da titolare, contro un avversario medio
    fonte_medie: str = "media di ruolo"  # "Leghe", "FotMob" o "media di ruolo"
    minuti_da_titolare: float = 80
    minuti_per_presenza: float | None = None
    nome_sos: str | None = None
    p_sos: float | None = None  # la percentuale come la dà SOS Fanta
    nome_fotmob: str | None = None
    id_fotmob: int | None = None
    stato_fotmob: str = ""  # cosa dice FotMob (formazione ufficiale o probabile, indisponibili), "" se niente
    dettaglio_fotmob: str = ""  # per gli infortunati, il rientro previsto
    p_titolare_sos: float | None = None  # prima dell'incrocio con FotMob, se FotMob l'ha cambiata
    minuti_stagione_precedente: float = 0.0  # minuti in Serie A nella stagione precedente, entrati in gol e assist attesi
    p_gol_quote: float | None = None  # probabilità di segnare secondo le quote (senza margine), se gioca
    p_assist_quote: float | None = None
    avvisi: list[str] = field(default_factory=list)

    @property
    def avversario(self) -> str:
        if not self.partita or not self.squadra_sos:
            return "-"
        return self.partita.avversario(self.squadra_sos)


@dataclass
class ParametriSquadra:
    nome: str
    gol_attesi: float  # nella partita della giornata
    gol_fatti_base: float  # contro un avversario medio, in campo neutro
    gol_subiti_base: float
    gol_attesi_quote: float | None = None  # solo dalle quote, se disponibili
    gol_attesi_modello: float | None = None  # dal modello tattico delle partite (o dalla formula semplice)
    fonte: str = "formula semplice"  # "modello tattico" o "formula semplice"


@dataclass
class ModelloGiornata:
    giocatori: list[ParametriGiocatore]
    squadre: dict[str, ParametriSquadra]  # chiave: chiave_squadra
    gruppi_ballottaggio: list[list[tuple[int, float]]]  # [(indice giocatore in rosa, probabilità)]
    avvisi: list[str]


def _misto(occasioni: float, reali: float, peso: float) -> float:
    """Gol (o assist) da contare: un misto tra occasioni (xG, xA) e reali, se FotMob dà le occasioni."""
    return peso * occasioni + (1 - peso) * reali if occasioni else reali


def _ristretto(valore: float, minuti: float, media_90: float) -> float:
    """Tasso per 90 minuti, ristretto verso la media di ruolo."""
    return (valore + media_90 * MINUTI_PESO_MEDIA / 90) / ((minuti + MINUTI_PESO_MEDIA) / 90)


def _forza(stats: StatsStagione, chiave: str, attacco: bool) -> float:
    """Forza in attacco (gol fatti) o debolezza in difesa (gol subiti) rispetto alla media: 1 = nella media."""
    media, media_xg = stats.media_gol_lega(), stats.media_xg_lega()
    s = stats.squadre.get(chiave)
    if not s or media <= 0:
        return 1.0
    valore = (s.gol_fatti_media if attacco else s.gol_subiti_media) / media
    xg = s.xg_fatti_media if attacco else s.xg_subiti_media
    if xg is not None and media_xg > 0:
        valore = (1 - PESO_XG_SQUADRA) * valore + PESO_XG_SQUADRA * xg / media_xg
    peso = s.partite / (s.partite + PARTITE_PESO_MEDIA_SQUADRA)
    return peso * valore + (1 - peso) * 1.0


def costruisci(
    rosa: list[GiocatoreRosa],
    probabili: Probabili,
    stats: StatsStagione,
    regole: Regole,
    quote: list[QuotePartita] | None = None,
    analisi: AnalisiGiornata | None = None,
    affidabilita: Affidabilita | None = None,
    formazioni: dict[tuple[str, str], fm.FormazioniPartita] | None = None,
) -> ModelloGiornata:
    """`affidabilita`: quanto ci hanno preso le probabili di SOS Fanta nelle giornate passate (corregge le percentuali).
    `formazioni`: formazioni e indisponibili di FotMob per (casa, trasferta) in chiavi squadra."""
    avvisi: list[str] = []
    affidabilita = affidabilita or Affidabilita()  # senza dati le percentuali di SOS Fanta restano come sono

    # Squadre che giocano questa giornata (secondo SOS Fanta) e gol attesi di ognuna.
    partita_di: dict[str, tuple[Partita, str]] = {}
    for p in probabili.partite:
        partita_di[chiave_squadra(p.casa)] = (p, p.casa)
        partita_di[chiave_squadra(p.trasferta)] = (p, p.trasferta)

    media_gol = stats.media_gol_lega()
    squadre: dict[str, ParametriSquadra] = {}
    for chiave, (p, nome) in partita_di.items():
        tattica = analisi.trova(p.casa, p.trasferta, chiave_squadra) if analisi else None
        if tattica:
            # Modello tattico: attacco di una squadra contro difesa dell'altra, dai numeri delle partite giocate.
            in_casa = p.in_casa(nome)
            gol = tattica.gol_casa if in_casa else tattica.gol_trasferta
            fatti, subiti = tattica.base_casa if in_casa else tattica.base_trasferta
            squadre[chiave] = ParametriSquadra(nome, gol, fatti, subiti, gol_attesi_modello=gol, fonte="modello tattico")
            continue
        avv = chiave_squadra(p.avversario(nome))
        casa = FATTORE_CASA if p.in_casa(nome) else FATTORE_TRASFERTA
        gol = media_gol * _forza(stats, chiave, True) * _forza(stats, avv, False) * casa
        squadre[chiave] = ParametriSquadra(
            nome=nome,
            gol_attesi=gol,
            gol_fatti_base=media_gol * _forza(stats, chiave, True),
            gol_subiti_base=media_gol * _forza(stats, chiave, False),
            gol_attesi_modello=gol,
        )

    # Rating medio della lega, per convertire il rating FotMob in voto.
    con_rating = [g for g in stats.giocatori if g.rating is not None and g.presenze > 0]
    rating_medio = (
        sum(g.rating * g.presenze for g in con_rating) / sum(g.presenze for g in con_rating) if con_rating else 6.7
    )

    risultato = []
    for g in rosa:
        par = ParametriGiocatore(rosa=g, minuti_da_titolare=MINUTI_DA_TITOLARE[g.ruolo])
        chiave = chiave_squadra(g.squadra)
        if chiave not in partita_di:
            par.avvisi.append(f"{g.squadra} non risulta tra le partite della giornata: lo considero assente.")
            risultato.append(par)
            continue
        partita, nome_squadra = partita_di[chiave]
        par.partita, par.squadra_sos, par.in_casa = partita, nome_squadra, partita.in_casa(nome_squadra)

        _applica_probabili(par, probabili, nome_squadra, affidabilita)
        _applica_stats(par, stats, chiave, rating_medio, analisi.giocatori_precedente if analisi else None)
        _applica_formazioni(par, formazioni or {}, affidabilita)
        _applica_leghe(par, regole)

        # Aggiustamento per la partita (avversario e campo): gol attesi della squadra in questa partita rispetto a
        # quelli contro un avversario medio in campo neutro, dove il giocatore ha fatto i suoi numeri.
        s = squadre[chiave]
        fattore = s.gol_attesi / s.gol_fatti_base if s.gol_fatti_base > 0 else 1.0
        par.gol_90_base, par.assist_90_base = par.gol_90, par.assist_90
        par.gol_90 *= fattore
        par.assist_90 *= fattore
        risultato.append(par)

    if quote:
        _applica_quote(risultato, squadre, probabili, stats, quote)

    # Ballottaggi che coinvolgono giocatori della rosa: solo uno dei due (o tre) partirà titolare.
    gruppi = []
    for b in probabili.ballottaggi:
        membri = []
        for nome, prob in zip(b.nomi, b.probabilita):
            for i, par in enumerate(risultato):
                if par.squadra_sos == b.squadra and par.nome_sos == nome:
                    p = affidabilita.p_titolare(par.stato_sos, prob, prob)
                    if par.p_titolare_sos is not None:  # FotMob l'ha cambiata: stesso cambio nel ballottaggio
                        p = par.p_titolare if par.stato_fotmob in fm.UFFICIALI or par.p_titolare_sos <= 0 else (
                            min(1.0, p * par.p_titolare / par.p_titolare_sos))
                    membri.append((i, p))
        totale = sum(prob for _, prob in membri)
        if totale > 1:  # con le percentuali corrette la somma può superare 1 di poco
            membri = [(i, prob / totale) for i, prob in membri]
        if membri:
            gruppi.append(membri)

    return ModelloGiornata(risultato, squadre, gruppi, avvisi)


def _applica_probabili(
    par: ParametriGiocatore, probabili: Probabili, squadra: str, affidabilita: Affidabilita
) -> None:
    g = par.rosa
    candidati = [x for x in probabili.giocatori if x.squadra == squadra]
    nome_cercato = g.nome_sosfanta or g.nome
    abb = abbina(nome_cercato, [x.nome for x in candidati])
    if abb.indice is None:
        if abb.ambigui:
            nomi = ", ".join(candidati[i].nome for i in abb.ambigui)
            par.avvisi.append(
                f"Su SOS Fanta '{g.nome}' è ambiguo ({nomi}): aggiungi \"nome_sosfanta\" nella rosa."
            )
        else:
            par.avvisi.append(
                f"'{g.nome}' non compare nelle probabili di {squadra} su SOS Fanta: "
                f"lo considero quasi certamente fuori (se è un errore aggiungi \"nome_sosfanta\" nella rosa)."
            )
        par.p_titolare = P_TITOLARE_NON_ELENCATO
        par.p_subentra = 0.0 if g.ruolo == "P" else P_SUBENTRA_NON_ELENCATO
        return

    x = candidati[abb.indice]
    par.nome_sos, par.stato_sos, par.p_sos = x.nome, x.stato, x.p_titolare
    # Le percentuali di SOS Fanta, corrette con quanto ci hanno preso nelle giornate passate (fanta/affidabilita.py).
    if x.stato == INDISPONIBILE:
        par.p_titolare = affidabilita.p_titolare(x.stato, x.p_titolare, 0.0)
        par.p_subentra = affidabilita.p_subentra(x.stato, x.p_titolare, 0.0)
        par.avvisi.append(f"{g.nome} è indisponibile ({x.nota or 'senza dettagli'}).")
        return
    if x.stato == DUBBIO:
        p_sos = x.p_titolare if x.p_titolare is not None else P_TITOLARE_IN_DUBBIO
        par.p_titolare = affidabilita.p_titolare(x.stato, x.p_titolare, p_sos)
        par.p_subentra = 0.0 if g.ruolo == "P" else affidabilita.p_subentra(x.stato, x.p_titolare, P_SUBENTRA_IN_DUBBIO)
        par.avvisi.append(f"{g.nome} è in dubbio.")
        return

    p_sos = x.p_titolare if x.p_titolare is not None else P_TITOLARE_NON_ELENCATO
    par.p_titolare = affidabilita.p_titolare(x.stato, x.p_titolare, p_sos)
    if g.ruolo == "P":
        par.p_subentra = P_SUBENTRA_PORTIERE
    elif p_sos >= 0.3:
        # Ha perso un ballottaggio (o rischia di perderlo): di solito entra comunque a partita in corso.
        par.p_subentra = affidabilita.p_subentra(x.stato, x.p_titolare, P_SUBENTRA_BALLOTTAGGIO)
    else:
        par.p_subentra = None  # deciso in _applica_stats in base a quanto ha giocato finora


def _sposta(p: float, log_odds: float) -> float:
    p = min(1 - 1e-6, max(1e-6, p))
    return 1 / (1 + math.exp(-(math.log(p / (1 - p)) + log_odds)))


def _applica_formazioni(
    par: ParametriGiocatore, formazioni: dict[tuple[str, str], fm.FormazioniPartita], affidabilita: Affidabilita
) -> None:
    """Incrocia la probabilità di giocare (da SOS Fanta) con quello che dice FotMob: formazione ufficiale (certezza),
    indisponibili e formazione probabile (spostamenti prudenti, corretti con i conteggi delle giornate passate)."""
    if par.partita is None or par.squadra_sos is None:
        return
    casa, trasferta = chiave_squadra(par.partita.casa), chiave_squadra(par.partita.trasferta)
    f = formazioni.get((casa, trasferta)) or formazioni.get((trasferta, casa))
    if f is None:
        return
    stato, dettaglio = fm.stato(f, par.squadra_sos, par.nome_fotmob or par.rosa.nome, par.id_fotmob)
    par.stato_fotmob, par.dettaglio_fotmob = stato, dettaglio
    if not stato:
        return
    par.p_titolare_sos = par.p_titolare
    if stato == fm.TITOLARE_UFFICIALE:
        par.p_titolare = 1.0
    elif stato == fm.PANCHINA_UFFICIALE:
        par.p_titolare = 0.0
    elif stato == fm.NON_CONVOCATO:
        par.p_titolare = par.p_subentra = 0.0
    else:
        spostamento = SPOSTAMENTO_FOTMOB[stato]
        f_sos = fascia(par.stato_sos, par.p_sos)
        par.p_titolare = affidabilita.p_titolare_incrocio(f_sos, stato, _sposta(par.p_titolare, spostamento))
        if par.p_subentra:
            par.p_subentra = affidabilita.p_subentra_incrocio(
                f_sos, stato, par.p_subentra * min(1.0, math.exp(spostamento))
            )
    if stato in (fm.SQUALIFICATO, fm.IN_NAZIONALE, fm.INFORTUNATO, fm.NON_CONVOCATO) and par.p_titolare_sos >= 0.5:
        dove = f" (rientro: {dettaglio})" if dettaglio else ""
        par.avvisi.append(
            f"{par.rosa.nome}: SOS Fanta lo dà titolare, ma per FotMob è {stato}{dove}. "
            f"Probabilità di partire titolare: {par.p_titolare_sos:.0%} → {par.p_titolare:.0%}."
        )


def _applica_stats(
    par: ParametriGiocatore, stats: StatsStagione, chiave: str, rating_medio: float,
    precedente: dict[int, dict[str, float]] | None = None,
) -> None:
    """Tassi, voto di partenza e minuti dalle statistiche FotMob della stagione; `precedente`: numeri della
    stagione precedente per id FotMob (minuti, gol, xG, assist, xA), che entrano in gol e assist attesi."""
    g = par.rosa
    candidati = [s for s in stats.giocatori if chiave_squadra(s.squadra) == chiave]
    abb = abbina(g.nome_fotmob or g.nome, [s.nome for s in candidati])
    s: StatGiocatore | None = candidati[abb.indice] if abb.indice is not None else None
    if s is None:
        if abb.ambigui:
            nomi = ", ".join(candidati[i].nome for i in abb.ambigui)
            par.avvisi.append(f"Su FotMob '{g.nome}' è ambiguo ({nomi}): aggiungi \"nome_fotmob\" nella rosa.")
        else:
            par.avvisi.append(
                f"'{g.nome}' non ha statistiche su FotMob in questa stagione: uso le medie di ruolo."
            )
        s = StatGiocatore(g.nome, g.squadra)
    else:
        par.nome_fotmob, par.id_fotmob = s.nome, s.id

    r = g.ruolo
    gol = _misto(s.xg, s.gol, PESO_XG)
    assist = _misto(s.xa, s.assist, PESO_XA)
    minuti = s.minuti
    p = (precedente or {}).get(s.id) if s.id is not None else None
    if p and p.get("minuti") and PESO_STAGIONE_PRECEDENTE > 0:
        gol += PESO_STAGIONE_PRECEDENTE * _misto(p["xg"], p["gol"], PESO_XG)
        assist += PESO_STAGIONE_PRECEDENTE * _misto(p["xa"], p["assist"], PESO_XA)
        minuti += PESO_STAGIONE_PRECEDENTE * p["minuti"]
        par.minuti_stagione_precedente = p["minuti"]
    par.gol_90 = _ristretto(gol, minuti, MEDIA_GOL_90[r])
    par.assist_90 = _ristretto(assist, minuti, MEDIA_ASSIST_90[r])
    par.gialli_90 = _ristretto(s.gialli, s.minuti, MEDIA_GIALLI_90[r])
    par.rossi_90 = _ristretto(s.rossi, s.minuti, MEDIA_ROSSI_90[r])
    par.autogol_90 = MEDIA_AUTOGOL_90[r]

    # Voto di partenza: media del ruolo, corretta con il rating FotMob (ristretto se ha poche partite).
    par.voto_medio = MEDIA_VOTO_RUOLO[r]
    if s.rating is not None and s.presenze:
        medio = rating_medio + SCARTO_RATING[r]  # rating medio del suo ruolo
        rating = (s.rating * s.presenze + medio * PARTITE_PESO_RATING) / (s.presenze + PARTITE_PESO_RATING)
        par.voto_medio = min(6.6, max(5.7, MEDIA_VOTO_RUOLO[r] + PESO_RATING[r] * (rating - medio)))
        par.fonte_medie = "FotMob"

    # Minuti da titolare: chi di solito esce prima (o gioca sempre 90') si discosta dal valore del ruolo.
    if s.presenze:
        par.minuti_per_presenza = s.minuti / s.presenze
        if r != "P" and s.presenze >= 4:
            proprio = min(90.0, par.minuti_per_presenza * 1.1)  # le presenze contano anche gli ingressi dalla panchina
            par.minuti_da_titolare = min(90.0, max(55.0, 0.5 * MINUTI_DA_TITOLARE[r] + 0.5 * proprio))

    if par.p_subentra is None:
        squadra = stats.squadre.get(chiave)
        partite = squadra.partite if squadra and squadra.partite else 0
        utilizzo = min(1.0, s.presenze / partite) if partite else 0.3
        par.p_subentra = min(0.5, max(0.05, 0.05 + 0.4 * utilizzo))


def _applica_leghe(par: ParametriGiocatore, regole: Regole) -> None:
    """Combina le stime con Media Voto e Fanta Media di Leghe Fantacalcio.

    - Voto medio: Media Voto di Leghe, avvicinata al voto di partenza (ruolo e rating FotMob) con il peso
      di PARTITE_PESO_VOTO partite: con 12 partite conta per il 40%.
    - Bonus medio a partita (giocatori di movimento): Fanta Media - Media Voto di Leghe, combinato con il bonus
      atteso dalle occasioni (xG, xA, cartellini) con il peso di PARTITE_PESO_BONUS partite: con 12 partite
      metà e metà. I tassi di gol e assist vengono riscalati per dare quel bonus medio.
    - Portieri: gol subiti, porta inviolata e rigori parati dipendono dalla partita e si calcolano nella
      simulazione; da Leghe si prende solo il voto.
    """
    g = par.rosa
    n = g.partite_a_voto or 0
    if g.media_voto is None or n <= 0:
        return
    r = g.ruolo
    par.voto_medio = (g.media_voto * n + par.voto_medio * PARTITE_PESO_VOTO) / (n + PARTITE_PESO_VOTO)
    par.fonte_medie = "Leghe"
    if r == "P" or g.fanta_media is None:
        return

    quota = (par.minuti_per_presenza or par.minuti_da_titolare) / 90
    positivo = (regole.bonus_gol[r] * par.gol_90 + regole.bonus_assist * par.assist_90) * quota
    malus = (
        -regole.malus_ammonizione * par.gialli_90
        - regole.malus_espulsione * par.rossi_90
        - regole.malus_autogol * par.autogol_90
    ) * quota
    if positivo <= 0.01:
        return
    bonus_occasioni = positivo - malus
    bonus_leghe = g.fanta_media - g.media_voto
    bonus = (bonus_leghe * n + bonus_occasioni * PARTITE_PESO_BONUS) / (n + PARTITE_PESO_BONUS)
    scala = min(SCALA_BONUS_MAX, max(SCALA_BONUS_MIN, (bonus + malus) / positivo))
    par.gol_90 *= scala
    par.assist_90 *= scala


def _trova_quote(quote: list[QuotePartita], partita: Partita) -> tuple[QuotePartita, bool] | None:
    """Le quote della partita; il secondo valore dice se casa e trasferta sono invertite."""
    kc, kt = chiave_squadra(partita.casa), chiave_squadra(partita.trasferta)
    for q in quote:
        if partita.inizio and q.inizio and abs((q.inizio - partita.inizio).total_seconds()) > 3 * 86400:
            continue  # stesse squadre, ma un'altra partita
        qc, qt = chiave_squadra(q.casa), chiave_squadra(q.trasferta)
        if (qc, qt) == (kc, kt):
            return q, False
        if (qc, qt) == (kt, kc):
            return q, True
    return None


def _applica_quote(
    giocatori: list[ParametriGiocatore],
    squadre: dict[str, ParametriSquadra],
    probabili: Probabili,
    stats: StatsStagione,
    quote: list[QuotePartita],
) -> None:
    """Sposta gol, assist e gol attesi delle squadre verso quanto dicono le quote dei bookmaker.

    Le quote "segna in qualsiasi momento" e "almeno un assist" sono valide solo se il giocatore gioca
    e contengono un margine. Per toglierlo, i gol attesi di tutti i giocatori quotati di una squadra
    (pesati per la probabilità che giochino) vengono riportati ai gol attesi della squadra secondo
    le quote 1X2 e Over/Under.
    """
    for partita in probabili.partite:
        trovata = _trova_quote(quote, partita)
        if not trovata:
            continue
        q, invertita = trovata
        if q.gol_casa is None:
            continue
        gol_quote = {
            chiave_squadra(partita.casa): q.gol_trasferta if invertita else q.gol_casa,
            chiave_squadra(partita.trasferta): q.gol_casa if invertita else q.gol_trasferta,
        }
        nomi_squadra = {chiave_squadra(partita.casa): partita.casa, chiave_squadra(partita.trasferta): partita.trasferta}

        for chiave, gol in gol_quote.items():
            s = squadre.get(chiave)
            if s:
                s.gol_attesi_quote = gol
                s.gol_attesi = PESO_QUOTE_SQUADRE * gol + (1 - PESO_QUOTE_SQUADRE) * s.gol_attesi

        # A quale squadra appartiene ogni giocatore quotato (quella in cui il nome corrisponde meglio),
        # e quanto è probabile che giochi.
        elenchi = {}
        for chiave, nome_squadra in nomi_squadra.items():
            sos = [g for g in probabili.giocatori if g.squadra == nome_squadra]
            fotmob = [g.nome for g in stats.giocatori if chiave_squadra(g.squadra) == chiave]
            elenchi[chiave] = (sos, fotmob + [g.nome for g in sos])
        per_squadra: dict[str, list[tuple[QuoteGiocatore, float]]] = {k: [] for k in gol_quote}
        for qg in q.giocatori:
            punteggi = sorted(((punteggio_migliore(qg.nome, nomi), k) for k, (_, nomi) in elenchi.items()), reverse=True)
            if punteggi[0][0] <= 0 or (len(punteggi) > 1 and punteggi[1][0] == punteggi[0][0]):
                continue  # non trovato, o trovato uguale in entrambe le squadre
            chiave = punteggi[0][1]
            sos = elenchi[chiave][0]
            abb_sos = abbina(qg.nome, [g.nome for g in sos])
            p_tit = sos[abb_sos.indice].p_titolare if abb_sos.indice is not None else None
            p_tit = 0.0 if p_tit is None else p_tit
            per_squadra[chiave].append((qg, p_tit + (1 - p_tit) * PARTECIPAZIONE_NON_TITOLARE))

        for chiave, quotati in per_squadra.items():
            if not quotati:
                continue
            somma_gol = sum(w * -math.log(1 - qg.p_gol) for qg, w in quotati if qg.p_gol and qg.p_gol < 1)
            somma_assist = sum(w * -math.log(1 - qg.p_assist) for qg, w in quotati if qg.p_assist and qg.p_assist < 1)
            scala_gol = min(MARGINE_MINIMO, gol_quote[chiave] / somma_gol) if somma_gol else MARGINE_MINIMO
            scala_assist = (
                min(MARGINE_MINIMO, QUOTA_GOL_CON_ASSIST * gol_quote[chiave] / somma_assist)
                if somma_assist
                else MARGINE_MINIMO
            )
            nomi_quotati = [qg.nome for qg, _ in quotati]
            for par in giocatori:
                if not par.squadra_sos or chiave_squadra(par.squadra_sos) != chiave:
                    continue
                abb = abbina(par.nome_fotmob or par.rosa.nome, nomi_quotati)
                if abb.indice is None and par.nome_fotmob:
                    abb = abbina(par.rosa.nome, nomi_quotati)
                if abb.indice is None:
                    continue
                qg = quotati[abb.indice][0]
                minuti = par.minuti_da_titolare / 90
                if qg.p_gol and qg.p_gol < 1:
                    attesi = -math.log(1 - qg.p_gol) * scala_gol
                    par.p_gol_quote = 1 - math.exp(-attesi)
                    par.gol_90 = PESO_QUOTE_GIOCATORI * attesi / minuti + (1 - PESO_QUOTE_GIOCATORI) * par.gol_90
                if qg.p_assist and qg.p_assist < 1:
                    attesi = -math.log(1 - qg.p_assist) * scala_assist
                    par.p_assist_quote = 1 - math.exp(-attesi)
                    par.assist_90 = PESO_QUOTE_GIOCATORI * attesi / minuti + (1 - PESO_QUOTE_GIOCATORI) * par.assist_90
