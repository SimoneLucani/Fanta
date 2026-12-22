"""Formazioni delle partite della giornata dalle pagine pubbliche di FotMob, da incrociare con le probabili di SOS Fanta.

La pagina di una partita non ancora giocata ha, nella sezione `lineup`:
- gli indisponibili di ogni squadra (infortunati con il rientro previsto, squalificati, convocati in nazionale), anche
  giorni prima;
- la formazione probabile ("predicted", del fornitore di dati Enetpulse), di solito solo dal giorno prima;
- la formazione ufficiale ("standard" con i titolari), circa un'ora prima del calcio d'inizio: all'ultimo giro prima
  della giornata, 45 minuti prima della prima partita, c'è quella delle prime partite.
Quando non c'è niente di questo FotMob mostra la formazione dell'ultima partita ("lastStarting11"), che non aggiunge
niente a SOS Fanta e non si usa.

Le pagine non si salvano: si leggono a ogni giro (una per partita della giornata).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from fanta.fonti.partite import URL_PARTITA, Incontro, _dati_pagina
from fanta.nomi import abbina, chiave_squadra, punteggio_migliore
from fanta.rete import ErroreRete, scarica

LAVORATORI = 4

# Stati di un giocatore secondo FotMob, dal più sicuro.
TITOLARE_UFFICIALE = "titolare nella formazione ufficiale"
PANCHINA_UFFICIALE = "in panchina nella formazione ufficiale"
NON_CONVOCATO = "non convocato"
SQUALIFICATO = "squalificato"
IN_NAZIONALE = "in nazionale"
INFORTUNATO = "infortunato"
IN_DUBBIO = "in dubbio"
TITOLARE_PROBABILE = "titolare nella probabile"
FUORI_PROBABILE = "fuori dalla probabile"
UFFICIALI = (TITOLARE_UFFICIALE, PANCHINA_UFFICIALE, NON_CONVOCATO)

# Rientri che FotMob scrive per chi è quasi pronto: si contano come "in dubbio", non come infortunati.
RIENTRI_VICINI = {"doubtful", "back in training"}


@dataclass
class Assente:
    id: int | None
    nome: str
    stato: str  # SQUALIFICATO, IN_NAZIONALE, INFORTUNATO o IN_DUBBIO
    rientro: str = ""  # come lo scrive FotMob, per esempio "Early January 2027"


@dataclass
class FormazioneSquadra:
    nome: str
    titolari: list[tuple[int | None, str]] = field(default_factory=list)  # (id FotMob, nome)
    panchina: list[tuple[int | None, str]] = field(default_factory=list)
    assenti: list[Assente] = field(default_factory=list)


@dataclass
class FormazioniPartita:
    id: str
    tipo: str  # "ufficiale", "probabile" o "" (solo indisponibili)
    casa: FormazioneSquadra
    trasferta: FormazioneSquadra

    def squadra(self, chiave: str) -> FormazioneSquadra | None:
        for s in (self.casa, self.trasferta):
            if chiave_squadra(s.nome) == chiave:
                return s
        return None


def _giocatori(elenco) -> list[tuple[int | None, str]]:
    return [(g.get("id"), g.get("name") or "") for g in elenco or [] if g.get("name")]


def _assente(g: dict) -> Assente:
    u = g.get("unavailability") or {}
    tipo, rientro = (u.get("type") or "").lower(), u.get("expectedReturn") or ""
    if tipo == "suspension":
        stato = SQUALIFICATO
    elif tipo == "internationalduty":
        stato = IN_NAZIONALE
    elif rientro.lower() in RIENTRI_VICINI:
        stato = IN_DUBBIO
    else:
        stato = INFORTUNATO
    return Assente(g.get("id"), g.get("name") or "", stato, rientro)


def leggi(lineup: dict, id_partita: str = "") -> FormazioniPartita:
    """Legge la sezione `lineup` della pagina di una partita non ancora iniziata."""
    tipo_fotmob = lineup.get("lineupType") or ""
    squadre = []
    for lato in ("homeTeam", "awayTeam"):
        t = lineup.get(lato) or {}
        squadre.append(FormazioneSquadra(
            nome=t.get("name") or "",
            titolari=_giocatori(t.get("starters")),
            panchina=_giocatori(t.get("subs")),
            assenti=[_assente(g) for g in t.get("unavailable") or []],
        ))
    con_titolari = all(len(s.titolari) == 11 for s in squadre)
    if tipo_fotmob == "predicted" and con_titolari:
        tipo = "probabile"
    elif tipo_fotmob == "standard" and con_titolari:
        tipo = "ufficiale"
    else:
        tipo = ""
    if tipo != "ufficiale":
        for s in squadre:
            s.panchina = []  # nella probabile la panchina non c'è; in "lastStarting11" è quella della partita prima
    if not tipo:
        for s in squadre:
            s.titolari = []
    return FormazioniPartita(str(lineup.get("matchId") or id_partita), tipo, squadre[0], squadre[1])


def scarica_formazioni(incontri: list[Incontro], adesso: datetime) -> dict[tuple[str, str], FormazioniPartita]:
    """Formazioni delle partite non ancora iniziate di `incontri`, per (casa, trasferta) in chiavi squadra.
    Le partite che FotMob non dà vengono saltate."""
    da_leggere = [i for i in incontri if not i.finita and (i.inizio is None or i.inizio > adesso)]

    def una(i: Incontro) -> FormazioniPartita | None:
        try:
            html = scarica(URL_PARTITA.format(id=i.id), usa_cache=False, salva=False)
            lineup = (_dati_pagina(html.decode("utf-8", errors="replace")).get("content") or {}).get("lineup")
            return leggi(lineup, i.id) if isinstance(lineup, dict) else None
        except (ErroreRete, ValueError, KeyError, TypeError, AttributeError):
            return None

    with ThreadPoolExecutor(LAVORATORI) as esecutore:
        lette = list(esecutore.map(una, da_leggere))
    return {
        (chiave_squadra(i.casa), chiave_squadra(i.trasferta)): f for i, f in zip(da_leggere, lette) if f is not None
    }


def stato(f: FormazioniPartita, squadra: str, nome: str, id_fotmob: int | None = None) -> tuple[str, str]:
    """Cosa dice FotMob di un giocatore: (stato, dettaglio), con stato "" se FotMob non dice niente.
    Il giocatore si cerca per id FotMob se c'è, altrimenti per nome tra quelli della sua squadra."""
    s = f.squadra(chiave_squadra(squadra))
    if s is None:
        return "", ""
    gruppi: list[tuple[str, list[tuple[int | None, str]]]] = [
        ("titolari", s.titolari), ("panchina", s.panchina), ("assenti", [(a.id, a.nome) for a in s.assenti]),
    ]
    trovato = None
    if id_fotmob is not None:
        trovato = next(((gruppo, j) for gruppo, elenco in gruppi for j, (gid, _) in enumerate(elenco)
                        if gid == id_fotmob), None)
    if trovato is None:
        tutti = [(gruppo, j, n) for gruppo, elenco in gruppi for j, (_, n) in enumerate(elenco)]
        if tutti and punteggio_migliore(nome, [n for *_, n in tutti]) > 0:
            abb = abbina(nome, [n for *_, n in tutti])
            if abb.indice is not None:
                trovato = tutti[abb.indice][:2]
    if trovato is not None and trovato[0] == "assenti":
        a = s.assenti[trovato[1]]
        return a.stato, a.rientro
    if f.tipo == "ufficiale":
        if trovato is None:
            # Non convocato solo se lo si cerca per id e la panchina c'è: un nome scritto diversamente non basta.
            return (NON_CONVOCATO, "") if id_fotmob is not None and len(s.panchina) >= 7 else ("", "")
        return (TITOLARE_UFFICIALE if trovato[0] == "titolari" else PANCHINA_UFFICIALE), ""
    if f.tipo == "probabile":
        return (TITOLARE_PROBABILE if trovato is not None and trovato[0] == "titolari" else FUORI_PROBABILE), ""
    return "", ""
