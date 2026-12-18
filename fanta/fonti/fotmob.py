"""Statistiche stagionali di Serie A (giocatori e squadre) da FotMob."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from fanta.nomi import chiave_squadra
from fanta.rete import scarica

ID_SERIE_A = 55
URL_PAGINA_STATS = "https://www.fotmob.com/leagues/55/stats/serie"
URL_STAT = "https://data.fotmob.com/stats/55/season/{stagione}/{nome}.json"


@dataclass
class StatGiocatore:
    nome: str
    squadra: str
    id: int | None = None  # id FotMob del giocatore (lo stesso delle partite)
    minuti: float = 0.0
    presenze: int = 0
    gol: float = 0.0
    xg: float = 0.0
    assist: float = 0.0
    xa: float = 0.0
    gialli: float = 0.0
    rossi: float = 0.0
    rating: float | None = None


@dataclass
class StatSquadra:
    nome: str
    partite: int
    gol_fatti_media: float
    gol_subiti_media: float
    xg_fatti_media: float | None = None
    xg_subiti_media: float | None = None


@dataclass
class StatsStagione:
    giocatori: list[StatGiocatore] = field(default_factory=list)
    squadre: dict[str, StatSquadra] = field(default_factory=dict)  # chiave: chiave_squadra(nome)

    def media_gol_lega(self) -> float:
        valori = [s.gol_fatti_media for s in self.squadre.values()]
        return sum(valori) / len(valori) if valori else 1.35

    def media_xg_lega(self) -> float:
        valori = [s.xg_fatti_media for s in self.squadre.values() if s.xg_fatti_media is not None]
        return sum(valori) / len(valori) if valori else 0.0


def trova_stagione(usa_cache: bool = True) -> str:
    """Ricava l'identificativo della stagione in corso dalla pagina delle statistiche di FotMob."""
    html = scarica(URL_PAGINA_STATS, durata_cache_s=86400, usa_cache=usa_cache).decode("utf-8", errors="replace")
    stagioni = re.findall(rf"data\.fotmob\.com/stats/{ID_SERIE_A}/season/(\d+)/", html)
    if not stagioni:
        raise RuntimeError("Non trovo la stagione in corso nella pagina di FotMob: forse il sito ha cambiato struttura.")
    return max(set(stagioni), key=stagioni.count)


def _lista(stagione: str, nome: str, usa_cache: bool) -> list[dict]:
    dati = json.loads(scarica(URL_STAT.format(stagione=stagione, nome=nome), durata_cache_s=6 * 3600, usa_cache=usa_cache))
    return dati["TopLists"][0]["StatList"]


def _id(valore) -> int | None:
    try:
        return int(valore)
    except (TypeError, ValueError):
        return None


def leggi_stats(liste: dict[str, list[dict]]) -> StatsStagione:
    """Costruisce le statistiche a partire dalle liste di FotMob (una per statistica)."""
    giocatori: dict[int, StatGiocatore] = {}

    def giocatore(riga: dict) -> StatGiocatore:
        pid = riga["ParticiantId"]  # sic: FotMob scrive così
        if pid not in giocatori:
            giocatori[pid] = StatGiocatore(riga["ParticipantName"], riga.get("TeamName") or "", _id(pid))
        g = giocatori[pid]
        g.minuti = max(g.minuti, float(riga.get("MinutesPlayed") or 0))
        g.presenze = max(g.presenze, int(riga.get("MatchesPlayed") or 0))
        return g

    for riga in liste.get("mins_played", []):
        giocatore(riga)
    for riga in liste.get("expected_goals", []):  # StatValue = xG, SubStatValue = gol
        g = giocatore(riga)
        g.xg, g.gol = float(riga["StatValue"]), float(riga.get("SubStatValue") or 0)
    for riga in liste.get("goals", []):  # copre anche chi ha segnato senza xG registrati
        g = giocatore(riga)
        g.gol = float(riga["StatValue"])
    for riga in liste.get("expected_assists", []):  # StatValue = xA, SubStatValue = assist
        g = giocatore(riga)
        g.xa, g.assist = float(riga["StatValue"]), float(riga.get("SubStatValue") or 0)
    for riga in liste.get("goal_assist", []):
        g = giocatore(riga)
        g.assist = float(riga["StatValue"])
    for riga in liste.get("yellow_card", []):  # StatValue = gialli, SubStatValue = rossi
        g = giocatore(riga)
        g.gialli, g.rossi = float(riga["StatValue"]), float(riga.get("SubStatValue") or 0)
    for riga in liste.get("red_card", []):
        g = giocatore(riga)
        g.rossi = float(riga["StatValue"])
    for riga in liste.get("rating", []):
        giocatore(riga).rating = float(riga["StatValue"])

    fatti = {chiave_squadra(r["ParticipantName"]): r for r in liste.get("goals_team_match", [])}
    subiti = {chiave_squadra(r["ParticipantName"]): r for r in liste.get("goals_conceded_team_match", [])}
    squadre = {}
    for chiave, r in fatti.items():
        s = subiti.get(chiave)
        partite = int(r.get("MatchesPlayed") or 0)
        squadre[chiave] = StatSquadra(
            nome=r["ParticipantName"],
            partite=partite,
            gol_fatti_media=float(r["SubStatValue"]) / partite if partite else float(r["StatValue"]),
            gol_subiti_media=(float(s["SubStatValue"]) / partite if partite else float(s["StatValue"])) if s else 1.35,
        )
    for nome_lista, campo in (("expected_goals_team", "xg_fatti_media"), ("expected_goals_conceded_team", "xg_subiti_media")):
        for r in liste.get(nome_lista, []):  # StatValue = xG totali della stagione
            s = squadre.get(chiave_squadra(r["ParticipantName"]))
            partite = int(r.get("MatchesPlayed") or 0)
            if s and partite:
                setattr(s, campo, float(r["StatValue"]) / partite)
    return StatsStagione(list(giocatori.values()), squadre)


LISTE = [
    "mins_played",
    "expected_goals",
    "goals",
    "expected_assists",
    "goal_assist",
    "yellow_card",
    "red_card",
    "rating",
    "goals_team_match",
    "goals_conceded_team_match",
    "expected_goals_team",
    "expected_goals_conceded_team",
]


def scarica_stats(usa_cache: bool = True) -> StatsStagione:
    stagione = trova_stagione(usa_cache)
    return leggi_stats({nome: _lista(stagione, nome, usa_cache) for nome in LISTE})
