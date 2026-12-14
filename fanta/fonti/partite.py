"""Le partite di Serie A una per una, dalle pagine pubbliche di FotMob.

Per ogni partita giocata si tengono:
- risultato e modulo delle due squadre;
- i numeri di squadra: xG su azione e da palla inattiva, tiri, grandi occasioni, tocchi in area avversaria,
  possesso, passaggi nella metà campo avversaria, cross, lanci, contrasti, intercetti, duelli aerei, angoli...;
- i tiri uno per uno, con la situazione (azione, contropiede, calcio piazzato, angolo, rigore);
- minuti, rating e numeri di ogni giocatore.

La pagina di una partita pesa circa 1 MB: se ne salva in cache solo questo riassunto, e solo a partita finita
(poi non cambia più).
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

from fanta.rete import CARTELLA_CACHE, ErroreRete, scarica

URL_CALENDARIO = "https://www.fotmob.com/leagues/55/fixtures/serie"
URL_PARTITA = "https://www.fotmob.com/match/{id}"
CARTELLA = CARTELLA_CACHE / "partite"
LAVORATORI = 4  # pagine scaricate insieme
VERSIONE = 1  # da cambiare se cambia il riassunto salvato


@dataclass
class Incontro:
    """Una partita del calendario."""

    id: str
    giornata: int | None
    casa: str
    trasferta: str
    inizio: datetime | None
    finita: bool
    gol_casa: int | None = None
    gol_trasferta: int | None = None


def _dati_pagina(html: str) -> dict:
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise ValueError("la pagina di FotMob non contiene i dati attesi")
    return json.loads(m.group(1))["props"]["pageProps"]


def _data(testo: str | None) -> datetime | None:
    if not testo:
        return None
    try:
        return datetime.fromisoformat(testo.replace("Z", "+00:00"))
    except ValueError:
        return None


def _pagina_calendario(stagione: str | None, usa_cache: bool) -> dict:
    url = URL_CALENDARIO + (f"?season={quote(stagione, safe='')}" if stagione else "")
    durata = 6 * 3600 if stagione is None else 30 * 86400
    return _dati_pagina(scarica(url, durata_cache_s=durata, usa_cache=usa_cache).decode("utf-8", errors="replace"))


def stagioni(usa_cache: bool = True) -> list[str]:
    """Le stagioni di Serie A su FotMob, dalla più recente ("2026/2027", "2025/2026", ...): la prima è quella in corso."""
    pagina = _pagina_calendario(None, usa_cache)
    in_corso = (pagina.get("details") or {}).get("selectedSeason")
    tutte = [s for s in pagina.get("allAvailableSeasons") or [] if isinstance(s, str)]
    if in_corso in tutte:
        return tutte[tutte.index(in_corso):]
    return [in_corso] + tutte if in_corso else tutte


def calendario(stagione: str | None = None, usa_cache: bool = True) -> list[Incontro]:
    """Le partite di una stagione ("2024/2025"; senza stagione, quella in corso)."""
    pagina = _pagina_calendario(stagione, usa_cache)
    incontri = []
    for p in (pagina.get("fixtures") or {}).get("allMatches") or []:
        stato = p.get("status") or {}
        gol = [None, None]
        if stato.get("finished") and not stato.get("cancelled"):
            m = re.match(r"\s*(\d+)\s*-\s*(\d+)", stato.get("scoreStr") or "")
            if m:
                gol = [int(m.group(1)), int(m.group(2))]
        try:
            giornata = int(p.get("round"))
        except (TypeError, ValueError):
            giornata = None
        incontri.append(Incontro(
            id=str(p["id"]), giornata=giornata, casa=p["home"]["name"], trasferta=p["away"]["name"],
            inizio=_data(stato.get("utcTime")), finita=gol[0] is not None, gol_casa=gol[0], gol_trasferta=gol[1],
        ))
    return incontri


def _numero(valore) -> float | None:
    """'2.11' -> 2.11, '174 (75%)' -> 174, 33 -> 33."""
    if isinstance(valore, (int, float)):
        return float(valore)
    if isinstance(valore, str):
        m = re.match(r"\s*(-?\d+(?:\.\d+)?)", valore)
        if m:
            return float(m.group(1))
    return None


def estrai(html: str) -> dict:
    """Il riassunto di una partita dalla sua pagina di FotMob."""
    pagina = _dati_pagina(html)
    generale = pagina.get("general") or {}
    contenuto = pagina.get("content") or {}
    intestazione = pagina.get("header") or {}
    id_squadre = [(generale.get("homeTeam") or {}).get("id"), (generale.get("awayTeam") or {}).get("id")]
    lato = {i: n for n, i in enumerate(id_squadre)}

    squadre = []
    gol = [t.get("score") for t in (intestazione.get("teams") or [])][:2]
    formazioni = contenuto.get("lineup") or {}
    for n, chiave in enumerate(("homeTeam", "awayTeam")):
        f = formazioni.get(chiave) or {}
        squadre.append(dict(
            nome=(generale.get(chiave) or {}).get("name"), id=id_squadre[n],
            gol=gol[n] if n < len(gol) else None, modulo=f.get("formation"), numeri={},
            titolari=[g.get("id") for g in f.get("starters") or []],
        ))
    periodi = ((contenuto.get("stats") or {}).get("Periods") or {}).get("All") or {}
    for gruppo in periodi.get("stats") or []:
        for s in gruppo.get("stats") or []:
            chiave, valori = s.get("key"), s.get("stats")
            if s.get("type") == "title" or not chiave or not isinstance(valori, list) or len(valori) != 2:
                continue
            for n in (0, 1):
                v = _numero(valori[n])
                if v is not None:
                    squadre[n]["numeri"][chiave] = v

    tiri = []
    for t in (contenuto.get("shotmap") or {}).get("shots") or []:
        if t.get("teamId") not in lato:
            continue
        tiri.append(dict(
            squadra=lato[t["teamId"]], giocatore=t.get("playerId"), nome=t.get("playerName"), minuto=t.get("min"),
            xg=float(t.get("expectedGoals") or 0.0), situazione=t.get("situation"), esito=t.get("eventType"),
            autogol=bool(t.get("isOwnGoal")), in_area=bool(t.get("isFromInsideBox")),
        ))

    giocatori = []
    titolari = {g for s in squadre for g in s["titolari"]}
    for g in (contenuto.get("playerStats") or {}).values():
        if g.get("teamId") not in lato:
            continue
        numeri = {}
        for gruppo in g.get("stats") or []:
            for s in (gruppo.get("stats") or {}).values():
                chiave, valore = s.get("key"), (s.get("stat") or {}).get("value")
                if chiave and isinstance(valore, (int, float)):
                    numeri[chiave] = float(valore)
        giocatori.append(dict(
            id=g.get("id"), nome=g.get("name"), squadra=lato[g["teamId"]], portiere=bool(g.get("isGoalkeeper")),
            titolare=g.get("id") in titolari, minuti=numeri.get("minutes_played", 0.0),
            rating=numeri.get("rating_title"), numeri=numeri,
        ))

    stato = intestazione.get("status") or {}
    return dict(
        versione=VERSIONE, id=str(generale.get("matchId")), campionato=generale.get("leagueId"),
        giornata=generale.get("matchRound"), inizio=generale.get("matchTimeUTCDate") or stato.get("utcTime"),
        finita=bool(stato.get("finished")) and not stato.get("cancelled"), xg=generale.get("coverageLevel") == "xG",
        squadre=squadre, tiri=tiri, giocatori=giocatori, zone=contenuto.get("attackingZones"),
    )


def partita(id_partita: str, usa_cache: bool = True, cartella: Path = CARTELLA) -> dict | None:
    """Il riassunto di una partita: dalla cache se è già finita e salvata, altrimenti da FotMob."""
    file = Path(cartella) / f"{id_partita}.json"
    if usa_cache and file.exists():
        dati = json.loads(file.read_text(encoding="utf-8"))
        if dati.get("versione") == VERSIONE:
            return dati
    try:
        html = scarica(URL_PARTITA.format(id=id_partita), usa_cache=False, salva=False)
        dati = estrai(html.decode("utf-8", errors="replace"))
    except (ErroreRete, ValueError, KeyError, TypeError):
        return None
    if dati["finita"]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
    return dati


def partite_giocate(
    incontri: list[Incontro], usa_cache: bool = True, cartella: Path = CARTELLA, lavoratori: int = LAVORATORI
) -> list[dict]:
    """I riassunti delle partite finite del calendario (quelle che FotMob non dà vengono saltate)."""
    finite = [i.id for i in incontri if i.finita]
    with ThreadPoolExecutor(lavoratori) as esecutore:
        riassunti = list(esecutore.map(lambda i: partita(i, usa_cache, cartella), finite))
    return [r for r in riassunti if r and r["finita"]]
