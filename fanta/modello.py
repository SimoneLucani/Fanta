"""Stima, per ogni giocatore della rosa, i parametri della sua prossima partita.

Combina tre cose:
- la probabilità di partire titolare (SOS Fanta);
- quanto rende il giocatore quando gioca (statistiche stagionali FotMob);
- la partita: forza dell'avversario e campo (casa o trasferta).

I tassi stagionali sono "ristretti" verso una media di ruolo: chi ha giocato poco
viene stimato vicino alla media, chi ha giocato tanto vicino ai suoi numeri.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fanta.config import GiocatoreRosa, Regole
from fanta.fonti.fotmob import StatGiocatore, StatsStagione
from fanta.fonti.sosfanta import DUBBIO, INDISPONIBILE, Partita, Probabili
from fanta.nomi import abbina, chiave_squadra

# Valori medi per ruolo, usati quando un giocatore ha pochi minuti (per 90 minuti giocati).
MEDIA_GOL_90 = {"P": 0.0, "D": 0.05, "C": 0.12, "A": 0.38}
MEDIA_ASSIST_90 = {"P": 0.005, "D": 0.06, "C": 0.10, "A": 0.12}
MEDIA_GIALLI_90 = {"P": 0.04, "D": 0.22, "C": 0.20, "A": 0.13}
MEDIA_ROSSI_90 = {"P": 0.004, "D": 0.012, "C": 0.010, "A": 0.006}
MINUTI_PESO_MEDIA = 450  # quanti minuti "fittizi" di media di ruolo si aggiungono ai dati reali

MINUTI_DA_TITOLARE = {"P": 90, "D": 84, "C": 78, "A": 74}
MINUTI_DA_SUBENTRATO = 20

FATTORE_CASA = 1.08
FATTORE_TRASFERTA = 0.93
PARTITE_PESO_MEDIA_SQUADRA = 5  # restringe la forza delle squadre verso la media a inizio stagione

# Voto e fantamedia: si usano Media Voto e Fanta Media di Leghe Fantacalcio (export della rosa),
# ristrette verso la media di ruolo con il peso di qualche partita "fittizia".
VOTO_MEDIO_TITOLARE = 6.0
MEDIA_VOTO_RUOLO = {"P": 6.1, "D": 6.0, "C": 6.0, "A": 6.0}
BONUS_MEDIO_RUOLO = {"P": -1.0, "D": 0.15, "C": 0.3, "A": 0.6}  # Fanta Media - Media Voto tipica
PARTITE_PESO_LEGHE = 3
SCALA_BONUS_MIN, SCALA_BONUS_MAX = 0.25, 4.0

# Se mancano i dati di Leghe: il rating di FotMob convertito in voto da pagella.
PESO_RATING = 0.45  # di quanto si sposta il voto per ogni punto di rating sopra o sotto la media
PARTITE_PESO_RATING = 3

# Probabilità di prendere voto partendo dalla panchina.
P_SUBENTRA_PORTIERE = 0.02
P_SUBENTRA_IN_DUBBIO = 0.12
P_SUBENTRA_NON_ELENCATO = 0.05
P_TITOLARE_IN_DUBBIO = 0.15
P_TITOLARE_NON_ELENCATO = 0.02


@dataclass
class ParametriGiocatore:
    rosa: GiocatoreRosa
    partita: Partita | None = None
    squadra_sos: str | None = None  # nome della squadra come lo scrive SOS Fanta
    in_casa: bool = False
    stato_sos: str = "non trovato"
    p_titolare: float = 0.0
    p_subentra: float = 0.0
    gol_90: float = 0.0
    assist_90: float = 0.0
    gialli_90: float = 0.0
    rossi_90: float = 0.0
    voto_medio: float = VOTO_MEDIO_TITOLARE
    fonte_medie: str = "media di ruolo"  # "Leghe", "FotMob" o "media di ruolo"
    minuti_da_titolare: float = 80
    minuti_per_presenza: float | None = None
    nome_sos: str | None = None
    nome_fotmob: str | None = None
    avvisi: list[str] = field(default_factory=list)

    @property
    def avversario(self) -> str:
        if not self.partita or not self.squadra_sos:
            return "-"
        return self.partita.avversario(self.squadra_sos)


@dataclass
class ParametriSquadra:
    """Gol attesi di una squadra nella sua partita della giornata."""

    nome: str
    gol_attesi: float


@dataclass
class ModelloGiornata:
    giocatori: list[ParametriGiocatore]
    squadre: dict[str, ParametriSquadra]  # chiave: chiave_squadra
    gruppi_ballottaggio: list[list[tuple[int, float]]]  # [(indice giocatore in rosa, probabilità)]
    avvisi: list[str]


def _ristretto(valore: float, minuti: float, media_90: float) -> float:
    """Tasso per 90 minuti, ristretto verso la media di ruolo."""
    return (valore + media_90 * MINUTI_PESO_MEDIA / 90) / ((minuti + MINUTI_PESO_MEDIA) / 90)


def _forza(stats: StatsStagione, chiave: str, attacco: bool) -> float:
    media = stats.media_gol_lega()
    s = stats.squadre.get(chiave)
    if not s or media <= 0:
        return 1.0
    valore = (s.gol_fatti_media if attacco else s.gol_subiti_media) / media
    peso = s.partite / (s.partite + PARTITE_PESO_MEDIA_SQUADRA)
    return peso * valore + (1 - peso) * 1.0


def costruisci(rosa: list[GiocatoreRosa], probabili: Probabili, stats: StatsStagione, regole: Regole) -> ModelloGiornata:
    avvisi: list[str] = []

    # Squadre che giocano questa giornata (secondo SOS Fanta) e gol attesi di ognuna.
    partita_di: dict[str, tuple[Partita, str]] = {}
    for p in probabili.partite:
        partita_di[chiave_squadra(p.casa)] = (p, p.casa)
        partita_di[chiave_squadra(p.trasferta)] = (p, p.trasferta)

    media_gol = stats.media_gol_lega()
    squadre: dict[str, ParametriSquadra] = {}
    for chiave, (p, nome) in partita_di.items():
        avv = chiave_squadra(p.avversario(nome))
        casa = FATTORE_CASA if p.in_casa(nome) else FATTORE_TRASFERTA
        squadre[chiave] = ParametriSquadra(
            nome=nome,
            gol_attesi=media_gol * _forza(stats, chiave, True) * _forza(stats, avv, False) * casa,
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

        _applica_probabili(par, probabili, nome_squadra)
        _applica_stats(par, stats, chiave, rating_medio)
        _applica_leghe(par, regole)

        # Aggiustamento per la partita: avversario e campo.
        avv = chiave_squadra(partita.avversario(nome_squadra))
        fattore = _forza(stats, avv, False) * (FATTORE_CASA if par.in_casa else FATTORE_TRASFERTA)
        par.gol_90 *= fattore
        par.assist_90 *= fattore
        risultato.append(par)

    # Ballottaggi che coinvolgono giocatori della rosa: solo uno dei due (o tre) partirà titolare.
    gruppi = []
    for b in probabili.ballottaggi:
        membri = []
        for nome, prob in zip(b.nomi, b.probabilita):
            for i, par in enumerate(risultato):
                if par.squadra_sos == b.squadra and par.nome_sos == nome:
                    membri.append((i, prob))
        if membri:
            gruppi.append(membri)

    return ModelloGiornata(risultato, squadre, gruppi, avvisi)


def _applica_probabili(par: ParametriGiocatore, probabili: Probabili, squadra: str) -> None:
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
    par.nome_sos, par.stato_sos = x.nome, x.stato
    if x.stato == INDISPONIBILE:
        par.p_titolare, par.p_subentra = 0.0, 0.0
        par.avvisi.append(f"{g.nome} è indisponibile ({x.nota or 'senza dettagli'}).")
        return
    if x.stato == DUBBIO:
        par.p_titolare = x.p_titolare if x.p_titolare is not None else P_TITOLARE_IN_DUBBIO
        par.p_subentra = 0.0 if g.ruolo == "P" else P_SUBENTRA_IN_DUBBIO
        par.avvisi.append(f"{g.nome} è in dubbio.")
        return

    par.p_titolare = x.p_titolare if x.p_titolare is not None else P_TITOLARE_NON_ELENCATO
    if g.ruolo == "P":
        par.p_subentra = P_SUBENTRA_PORTIERE
    elif par.p_titolare >= 0.3:
        # Ha perso un ballottaggio: di solito entra comunque a partita in corso.
        par.p_subentra = 0.45
    else:
        par.p_subentra = None  # deciso in _applica_stats in base a quanto ha giocato finora


def _applica_stats(par: ParametriGiocatore, stats: StatsStagione, chiave: str, rating_medio: float) -> None:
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
        par.nome_fotmob = s.nome

    r = g.ruolo
    par.gol_90 = _ristretto(0.5 * s.gol + 0.5 * s.xg if s.xg else s.gol, s.minuti, MEDIA_GOL_90[r])
    par.assist_90 = _ristretto(0.5 * s.assist + 0.5 * s.xa if s.xa else s.assist, s.minuti, MEDIA_ASSIST_90[r])
    par.gialli_90 = _ristretto(s.gialli, s.minuti, MEDIA_GIALLI_90[r])
    par.rossi_90 = _ristretto(s.rossi, s.minuti, MEDIA_ROSSI_90[r])

    if s.rating is not None and s.presenze:
        rating = (s.rating * s.presenze + rating_medio * PARTITE_PESO_RATING) / (s.presenze + PARTITE_PESO_RATING)
        par.voto_medio = min(6.7, max(5.6, VOTO_MEDIO_TITOLARE + PESO_RATING * (rating - rating_medio)))
        par.fonte_medie = "FotMob"
    par.minuti_per_presenza = s.minuti / s.presenze if s.presenze else None

    if par.p_subentra is None:
        squadra = stats.squadre.get(chiave)
        partite = squadra.partite if squadra and squadra.partite else 0
        utilizzo = min(1.0, s.presenze / partite) if partite else 0.3
        par.p_subentra = min(0.5, max(0.05, 0.05 + 0.4 * utilizzo))


def _applica_leghe(par: ParametriGiocatore, regole: Regole) -> None:
    """Usa Media Voto e Fanta Media di Leghe Fantacalcio.

    - Il voto medio è la Media Voto di Leghe.
    - Per i giocatori di movimento, i tassi di gol e assist di FotMob vengono riscalati in modo che
      il bonus medio a partita (gol e assist meno cartellini) sia pari a Fanta Media - Media Voto di Leghe.
      Da FotMob resta così solo come quel bonus si distribuisce e quanto cambia con l'avversario.
    - Per i portieri il bonus (gol subiti e porta inviolata) dipende soprattutto dalla partita,
      quindi resta quello calcolato dalla simulazione.
    """
    g = par.rosa
    n = g.partite_a_voto or 0
    if g.media_voto is None or n <= 0:
        return
    r = g.ruolo
    par.voto_medio = (g.media_voto * n + MEDIA_VOTO_RUOLO[r] * PARTITE_PESO_LEGHE) / (n + PARTITE_PESO_LEGHE)
    par.fonte_medie = "Leghe"
    if r == "P" or g.fanta_media is None:
        return

    bonus = g.fanta_media - g.media_voto
    bonus = (bonus * n + BONUS_MEDIO_RUOLO[r] * PARTITE_PESO_LEGHE) / (n + PARTITE_PESO_LEGHE)
    quota = (par.minuti_per_presenza or par.minuti_da_titolare) / 90
    positivo = (regole.bonus_gol[r] * par.gol_90 + regole.bonus_assist * par.assist_90) * quota
    cartellini = (-regole.malus_ammonizione * par.gialli_90 - regole.malus_espulsione * par.rossi_90) * quota
    if positivo <= 0.01:
        return
    scala = min(SCALA_BONUS_MAX, max(SCALA_BONUS_MIN, (bonus + cartellini) / positivo))
    par.gol_90 *= scala
    par.assist_90 *= scala
