"""Quote dei bookmaker da The Odds API (https://the-odds-api.com).

- Quote delle partite (1X2 e Over/Under) da bookmaker europei: da queste si ricavano i gol attesi di
  ogni squadra, e quindi porta inviolata e gol subiti.
- Quote dei giocatori ("segna in qualsiasi momento" e "almeno un assist") da bookmaker statunitensi,
  gli unici che le offrono per la Serie A tramite questo servizio.

Serve una chiave gratuita: variabile d'ambiente ODDS_API_KEY oppure file chiave_odds_api.txt nella
cartella del programma. Ogni avvio senza cache consuma circa 2 crediti più 2 per ogni partita
(il piano gratuito ne dà 500 al mese).
"""

from __future__ import annotations

import json
import os
import statistics
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from fanta.rete import CARTELLA_CACHE, ULTIME_INTESTAZIONI, ErroreRete, scarica

URL_BASE = "https://api.the-odds-api.com/v4/sports/soccer_italy_serie_a"
URL_SPORT = "https://api.the-odds-api.com/v4/sports"
REGIONI_PARTITE = "eu"
MERCATI_PARTITE = "h2h,totals"
REGIONI_GIOCATORI = "us"
MERCATI_GIOCATORI = "player_goal_scorer_anytime,player_assists"
DURATA_CACHE_S = 6 * 3600
FILE_CHIAVE = "chiave_odds_api.txt"
DOVE_CHIAVE = (
    "Sul telefono va nel secret ODDS_API_KEY del repository GitHub (Settings → Secrets and variables → Actions); "
    f"sul computer nel file {FILE_CHIAVE}."
)
CREDITI_MINIMI = 10  # sotto questa riserva non si scaricano più le quote dei marcatori
# Quote su cui si è basato il consiglio di ogni giornata, di tutti i giocatori quotati (solo nella cache): servono a
# misurare, quando ci saranno abbastanza giornate, quanto pesare le quote dei marcatori rispetto al modello.
FILE_AL_BLOCCO = CARTELLA_CACHE / "quote_al_blocco.json"


class ErroreQuote(RuntimeError):
    pass


@dataclass
class QuoteGiocatore:
    nome: str
    p_gol: float | None = None  # probabilità implicita nella quota (con il margine del bookmaker), se gioca
    p_assist: float | None = None


@dataclass
class QuotePartita:
    id: str
    casa: str
    trasferta: str
    inizio: datetime | None
    p_casa: float | None = None  # 1X2 senza margine, media tra i bookmaker
    p_pareggio: float | None = None
    p_trasferta: float | None = None
    p_over: float | None = None  # Over sulla linea `linea`, senza margine
    linea: float | None = None
    gol_casa: float | None = None  # gol attesi ricavati dalle quote
    gol_trasferta: float | None = None
    giocatori: list[QuoteGiocatore] = field(default_factory=list)


# --- Chiave --------------------------------------------------------------------------------------


def chiave_api(cartella: Path) -> str | None:
    chiave = os.environ.get("ODDS_API_KEY", "").strip()
    if chiave:
        return chiave
    file = cartella / FILE_CHIAVE
    if file.exists():
        return file.read_text(encoding="utf-8").strip() or None
    return None


# --- Probabilità ------------------------------------------------------------------------------------


def senza_margine(prezzi: list[float]) -> list[float]:
    """Probabilità di esiti che si escludono a vicenda, togliendo il margine del bookmaker."""
    grezze = [1 / p for p in prezzi]
    totale = sum(grezze)
    return [g / totale for g in grezze]


def _poisson(media: np.ndarray, massimo: int = 12) -> np.ndarray:
    k = np.arange(massimo + 1)
    log_fatt = np.cumsum(np.log(np.maximum(k, 1)))
    return np.exp(k * np.log(media[..., None]) - media[..., None] - log_fatt)


def _errore(gc: np.ndarray, gt: np.ndarray, obiettivo: tuple, linea: float | None) -> np.ndarray:
    lc, lt = np.meshgrid(gc, gt, indexing="ij")
    pc, pt = _poisson(lc), _poisson(lt)
    risultati = pc[..., :, None] * pt[..., None, :]  # [i, j, gol casa, gol trasferta]
    n = risultati.shape[-1]
    diff = np.subtract.outer(np.arange(n), np.arange(n))
    p_casa, p_pareggio, p_trasferta, p_over = obiettivo
    errore = (
        ((risultati * (diff > 0)).sum(axis=(-2, -1)) - p_casa) ** 2
        + ((risultati * (diff == 0)).sum(axis=(-2, -1)) - p_pareggio) ** 2
        + ((risultati * (diff < 0)).sum(axis=(-2, -1)) - p_trasferta) ** 2
    )
    if p_over is not None and linea is not None:
        somma = np.add.outer(np.arange(n), np.arange(n))
        errore = errore + ((risultati * (somma > linea)).sum(axis=(-2, -1)) - p_over) ** 2
    return errore


def gol_attesi(
    p_casa: float, p_pareggio: float, p_trasferta: float, p_over: float | None = None, linea: float | None = None
) -> tuple[float, float]:
    """Gol attesi delle due squadre (modello di Poisson) che riproducono al meglio le probabilità 1X2 e Over/Under."""
    obiettivo = (p_casa, p_pareggio, p_trasferta, p_over)
    griglia = np.arange(0.1, 4.51, 0.05)  # prima una griglia larga...
    e = _errore(griglia, griglia, obiettivo, linea)
    i, j = np.unravel_index(np.argmin(e), e.shape)
    fine_c = np.arange(max(0.05, griglia[i] - 0.05), griglia[i] + 0.051, 0.005)  # ...poi una fine intorno al minimo
    fine_t = np.arange(max(0.05, griglia[j] - 0.05), griglia[j] + 0.051, 0.005)
    e = _errore(fine_c, fine_t, obiettivo, linea)
    i, j = np.unravel_index(np.argmin(e), e.shape)
    return round(float(fine_c[i]), 3), round(float(fine_t[j]), 3)


# --- Lettura delle risposte -------------------------------------------------------------------------


def leggi_partite(dati: list[dict]) -> list[QuotePartita]:
    """Legge la risposta dell'endpoint /odds con i mercati h2h e totals."""
    partite = []
    for ev in dati:
        casa, trasferta = ev["home_team"], ev["away_team"]
        inizio = datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00")) if ev.get("commence_time") else None
        q = QuotePartita(ev["id"], casa, trasferta, inizio)
        tripletti, over_per_linea = [], {}
        for b in ev.get("bookmakers", []):
            for m in b.get("markets", []):
                esiti = m.get("outcomes", [])
                if m.get("key") == "h2h":
                    prezzi = {o["name"]: o["price"] for o in esiti}
                    if casa in prezzi and trasferta in prezzi and "Draw" in prezzi:
                        tripletti.append(senza_margine([prezzi[casa], prezzi["Draw"], prezzi[trasferta]]))
                elif m.get("key") == "totals":
                    per_linea: dict[float, dict[str, float]] = {}
                    for o in esiti:
                        if o.get("point") is not None:
                            per_linea.setdefault(float(o["point"]), {})[o["name"]] = o["price"]
                    for linea, prezzi in per_linea.items():
                        if "Over" in prezzi and "Under" in prezzi:
                            over_per_linea.setdefault(linea, []).append(senza_margine([prezzi["Over"], prezzi["Under"]])[0])
        if tripletti:
            q.p_casa, q.p_pareggio, q.p_trasferta = (statistics.fmean(t[k] for t in tripletti) for k in range(3))
        if over_per_linea:
            # La linea quotata da più bookmaker (di solito 2,5).
            q.linea = max(over_per_linea, key=lambda x: (len(over_per_linea[x]), x == 2.5))
            q.p_over = statistics.fmean(over_per_linea[q.linea])
        if q.p_casa is not None:
            q.gol_casa, q.gol_trasferta = gol_attesi(q.p_casa, q.p_pareggio, q.p_trasferta, q.p_over, q.linea)
        partite.append(q)
    return partite


def leggi_giocatori(evento: dict) -> list[QuoteGiocatore]:
    """Legge le quote dei giocatori di una partita (endpoint /events/{id}/odds)."""
    gol: dict[str, list[float]] = {}
    assist: dict[str, list[float]] = {}
    for b in evento.get("bookmakers", []):
        for m in b.get("markets", []):
            for o in m.get("outcomes", []):
                nome, prezzo = o.get("description"), o.get("price")
                if not nome or not prezzo or prezzo <= 1:
                    continue
                if m.get("key") == "player_goal_scorer_anytime" and o.get("name") == "Yes":
                    gol.setdefault(nome, []).append(1 / prezzo)
                elif m.get("key") == "player_assists" and o.get("name") == "Over" and float(o.get("point", 0.5)) < 1:
                    assist.setdefault(nome, []).append(1 / prezzo)
    return [
        QuoteGiocatore(
            nome,
            statistics.median(gol[nome]) if nome in gol else None,
            statistics.median(assist[nome]) if nome in assist else None,
        )
        for nome in sorted(set(gol) | set(assist))
    ]


# --- Download -----------------------------------------------------------------------------------------


def _scarica_json(url: str, chiave: str | None, usa_cache: bool, durata_s: float, solo_cache: bool = False):
    try:
        contenuto = scarica(
            url,
            durata_cache_s=durata_s,
            usa_cache=usa_cache,
            intestazioni={"x-api-key": chiave} if chiave else None,
            solo_cache=solo_cache,
        )
    except ErroreRete as e:
        if solo_cache:
            raise ErroreQuote("Nessuna quota salvata in precedenza.") from e
        if e.stato == 401:
            raise ErroreQuote(
                f"The Odds API rifiuta la chiave (o manca). {DOVE_CHIAVE}"
            ) from e
        if e.stato == 429:
            raise ErroreQuote("Crediti di The Odds API esauriti per questo mese.") from e
        raise ErroreQuote(str(e)) from e
    return json.loads(contenuto)


def verifica_chiave(cartella: Path) -> tuple[str, str | None]:
    """Controlla la chiave senza spendere crediti (l'elenco degli sport è gratuito).
    Restituisce l'esito ("ok", "manca", "rifiutata" o "errore") e i crediti rimasti."""
    chiave = chiave_api(cartella)
    if not chiave:
        return "manca", None
    try:
        scarica(URL_SPORT, durata_cache_s=0, usa_cache=False, intestazioni={"x-api-key": chiave})
    except ErroreRete as e:
        return ("rifiutata" if e.stato == 401 else "errore"), None
    return "ok", crediti_rimasti()


def crediti_rimasti() -> str | None:
    for intestazioni in reversed(list(ULTIME_INTESTAZIONI.values())):
        for k, v in intestazioni.items():
            if k.lower() == "x-requests-remaining":
                return v
    return None


def scarica_quote(
    cartella: Path,
    servono: set[tuple[str, str]] | None = None,
    usa_cache: bool = True,
    durata_s: float = DURATA_CACHE_S,
    solo_cache: bool = False,
    avvisi: list[str] | None = None,
) -> list[QuotePartita]:
    """Quote delle partite di Serie A in programma. `servono` limita le quote dei giocatori alle partite
    indicate come coppie (casa, trasferta) di chiavi squadra, per risparmiare crediti. Con `solo_cache`
    non spende crediti: usa le ultime quote salvate. Se i crediti stanno finendo, le quote dei giocatori
    non vengono più scaricate (restano quelle salvate) e lo si scrive in `avvisi`."""
    from fanta.nomi import chiave_squadra

    chiave = None if solo_cache else chiave_api(cartella)
    partite = leggi_partite(
        _scarica_json(
            f"{URL_BASE}/odds?regions={REGIONI_PARTITE}&markets={MERCATI_PARTITE}&oddsFormat=decimal&dateFormat=iso",
            chiave,
            usa_cache,
            durata_s,
            solo_cache,
        )
    )
    da_scaricare = [
        q for q in partite if servono is None or (chiave_squadra(q.casa), chiave_squadra(q.trasferta)) in servono
    ]
    crediti = crediti_rimasti()
    risparmio = not solo_cache and crediti is not None and int(crediti) < CREDITI_MINIMI + 2 * len(da_scaricare)
    if risparmio and avvisi is not None:
        avvisi.append(
            f"Restano solo {crediti} crediti di The Odds API: le quote dei marcatori non vengono più aggiornate "
            "(si usano quelle salvate, se ci sono). I crediti si ricaricano all'inizio del mese."
        )
    for q in da_scaricare:
        try:
            evento = _scarica_json(
                f"{URL_BASE}/events/{q.id}/odds?regions={REGIONI_GIOCATORI}&markets={MERCATI_GIOCATORI}"
                "&oddsFormat=decimal&dateFormat=iso",
                chiave,
                usa_cache,
                durata_s,
                solo_cache or risparmio,
            )
        except ErroreQuote:
            continue  # le quote dei giocatori di una partita possono mancare: si va avanti con le altre
        q.giocatori = leggi_giocatori(evento)
    return partite


# --- Quote al blocco della giornata ---------------------------------------------------------------------------------


def registra_al_blocco(chiave: str, quote: list[QuotePartita], adesso: datetime, file: Path = FILE_AL_BLOCCO) -> None:
    """Salva le quote su cui si basa il consiglio della giornata `chiave`: partite (1X2, Over/Under, gol attesi) e
    marcatori e assist di tutti i giocatori quotati. Si sostituiscono a ogni giro prima della giornata, quindi resta
    quella dell'ultimo giro, il consiglio che si consegna. Le altre giornate restano."""
    try:
        dati = json.loads(Path(file).read_text(encoding="utf-8"))
        if not isinstance(dati, dict):
            dati = {}
    except (OSError, ValueError):
        dati = {}
    dati[chiave] = {
        "salvate": adesso.isoformat(),
        "partite": [
            {
                "casa": q.casa, "trasferta": q.trasferta, "inizio": q.inizio.isoformat() if q.inizio else None,
                "p_casa": q.p_casa, "p_pareggio": q.p_pareggio, "p_trasferta": q.p_trasferta,
                "p_over": q.p_over, "linea": q.linea, "gol_casa": q.gol_casa, "gol_trasferta": q.gol_trasferta,
                "giocatori": [[g.nome, g.p_gol, g.p_assist] for g in q.giocatori],
            }
            for q in quote
        ],
    }
    Path(file).parent.mkdir(parents=True, exist_ok=True)
    Path(file).write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
