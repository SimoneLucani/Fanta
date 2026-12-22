#!/usr/bin/env python3
"""Quanto pesare le quote dei marcatori e degli assist (PESO_QUOTE_GIOCATORI in fanta/modello.py).

Per ogni partita della stagione di cui ci sono in cache le quote dei giocatori (scaricate prima della partita) rifà le
stime del modello con i soli dati di prima della giornata: numeri FotMob delle partite già giocate e della stagione
precedente, gol attesi delle squadre dal modello tattico e dalle quote. Poi confronta, sui titolari non portieri
quotati, gol e assist veri con il misto peso × quote + (1 − peso) × modello, per pesi da 0 a 1 (log-verosimiglianza
di "segna almeno un gol" e "fa almeno un assist": più alta è meglio). L'incertezza viene da 2000 ricampionamenti
delle partite.

Uso, dalla cartella del progetto:

    python strumenti/peso_quote.py

Differenze rispetto al programma: manca la parte Fanta Media di Leghe (pesa circa il 13%, si conosce solo per la
rosa), il ruolo viene dalla linea del modulo in cui il giocatore parte (gli esterni di un 3-5-2 contano come
centrocampisti) e la probabilità di giocare, che serve a togliere il margine dalle quote, viene da chi è partito
titolare davvero. Le partite le cui quote sono state scaricate a partita iniziata si saltano.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fanta import modello as M  # noqa: E402
from fanta import tattica as T  # noqa: E402
from fanta.fonti import quote as Q  # noqa: E402
from fanta.fonti.partite import calendario, partite_giocate, stagioni  # noqa: E402
from fanta.nomi import abbina, chiave_squadra, punteggio_migliore  # noqa: E402
from fanta.rete import CARTELLA_CACHE  # noqa: E402

PESI = [i / 20 for i in range(21)]
RICAMPIONAMENTI = 2000


def quote_giocatori_in_cache() -> dict[tuple[str, str], tuple[list[Q.QuoteGiocatore], datetime]]:
    """Le quote dei giocatori salvate in cache, per partita (casa, trasferta), con l'ora in cui sono state scaricate."""
    trovate = {}
    for f in CARTELLA_CACHE.iterdir():
        if not f.is_file() or f.suffix:
            continue
        try:
            testo = f.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if "player_goal_scorer_anytime" not in testo:
            continue
        ev = json.loads(testo)
        if not isinstance(ev, dict) or "home_team" not in ev:
            continue
        inizio = datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
        scaricate = datetime.fromtimestamp(f.stat().st_mtime, inizio.tzinfo)
        if scaricate >= inizio:
            continue  # quote "live": non valgono come previsione
        trovate[(chiave_squadra(ev["home_team"]), chiave_squadra(ev["away_team"]))] = (Q.leggi_giocatori(ev), scaricate)
    return trovate


def quote_partite_in_cache() -> dict[tuple[str, str], Q.QuotePartita]:
    url = f"{Q.URL_BASE}/odds?regions={Q.REGIONI_PARTITE}&markets={Q.MERCATI_PARTITE}&oddsFormat=decimal&dateFormat=iso"
    file = CARTELLA_CACHE / hashlib.sha1(url.encode()).hexdigest()
    if not file.exists():
        return {}
    scaricate = datetime.fromtimestamp(file.stat().st_mtime).astimezone()
    return {
        (chiave_squadra(q.casa), chiave_squadra(q.trasferta)): q
        for q in Q.leggi_partite(json.loads(file.read_text(encoding="utf-8")))
        if q.inizio is None or q.inizio > scaricate
    }


def reparti(partite: list[dict]) -> dict[int, str]:
    """Ruolo (D/C/A) di ogni giocatore dalle linee del modulo in cui è partito titolare più spesso."""
    conta: dict[int, Counter] = defaultdict(Counter)
    for p in partite:
        for s in p["squadre"]:
            linee = [int(x) for x in (s.get("modulo") or "").split("-") if x.isdigit()]
            tit = s.get("titolari") or []
            if not linee or len(tit) != 1 + sum(linee):
                continue
            pos = 1
            for i, n in enumerate(linee):
                ruolo = "D" if i == 0 else ("A" if i == len(linee) - 1 else "C")
                for gid in tit[pos:pos + n]:
                    conta[gid][ruolo] += 1
                pos += n
    return {g: c.most_common(1)[0][0] for g, c in conta.items()}


def _attesi(p: float | None) -> float | None:
    return -math.log(1 - p) if p and p < 1 else None


def righe_titolari() -> list[dict]:
    elenco = stagioni(True)
    attuale = calendario(None, True)
    correnti = partite_giocate(attuale)
    precedenti = partite_giocate(calendario(elenco[1], True))
    nomi_squadre = sorted({i.casa for i in attuale} | {i.trasferta for i in attuale})
    quote_g, quote_p = quote_giocatori_in_cache(), quote_partite_in_cache()
    num_prec = T.numeri_giocatori(precedenti)

    righe = []
    for giornata in sorted({p.get("giornata") for p in correnti}, key=lambda g: int(g)):
        della = [p for p in correnti if p.get("giornata") == giornata
                 and (chiave_squadra(p["squadre"][0]["nome"]), chiave_squadra(p["squadre"][1]["nome"])) in quote_g]
        if not della:
            continue
        inizio = min(p["inizio"] for p in della)
        prima = [p for p in correnti if p["inizio"] < inizio]
        incontri = [(p["squadre"][0]["nome"], p["squadre"][1]["nome"]) for p in della]
        an = T.analizza(incontri, prima, precedenti, T.PARAMETRI, nomi_squadre, elenco[0], chiave_squadra)
        num = T.numeri_giocatori(prima)
        ruoli = reparti(prima + precedenti)
        presenze = Counter(g["id"] for p in prima for g in p["giocatori"] if g.get("minuti"))
        for p in della:
            casa, trasf = p["squadre"][0]["nome"], p["squadre"][1]["nome"]
            k = (chiave_squadra(casa), chiave_squadra(trasf))
            qg = quote_g[k][0]
            a = an.trova(casa, trasf, chiave_squadra)
            qp = quote_p.get(k)
            for lato in (0, 1):
                tattico = a.gol_casa if lato == 0 else a.gol_trasferta
                base_fatti = (a.base_casa if lato == 0 else a.base_trasferta)[0]
                gol_q = (qp.gol_casa if lato == 0 else qp.gol_trasferta) if qp and qp.gol_casa is not None else tattico
                fattore = (M.PESO_QUOTE_SQUADRE * gol_q + (1 - M.PESO_QUOTE_SQUADRE) * tattico) / base_fatti
                gioc = [g for g in p["giocatori"] if g["squadra"] == lato]
                nomi, altra = [g["nome"] for g in gioc], [g["nome"] for g in p["giocatori"] if g["squadra"] != lato]
                miei, fuori = [], []
                for q in qg:
                    ab = abbina(q.nome, nomi)
                    if ab.indice is not None and punteggio_migliore(q.nome, nomi) > punteggio_migliore(q.nome, altra):
                        miei.append((q, gioc[ab.indice]))
                    elif abbina(q.nome, altra).indice is None:
                        fuori.append(q)  # quotato ma non sceso in campo: di una delle due squadre, non si sa quale
                peso = lambda g: 1.0 if g["titolare"] else M.PARTECIPAZIONE_NON_TITOLARE  # noqa: E731
                somme = []
                for campo in ("p_gol", "p_assist"):
                    s = sum(peso(g) * _attesi(getattr(q, campo)) for q, g in miei if _attesi(getattr(q, campo)))
                    s += sum(M.PARTECIPAZIONE_NON_TITOLARE * _attesi(getattr(q, campo))
                             for q in fuori if _attesi(getattr(q, campo))) / 2
                    somme.append(s)
                scala_g = min(M.MARGINE_MINIMO, gol_q / somme[0]) if somme[0] else M.MARGINE_MINIMO
                scala_a = min(M.MARGINE_MINIMO, M.QUOTA_GOL_CON_ASSIST * gol_q / somme[1]) if somme[1] else M.MARGINE_MINIMO
                for q, g in miei:
                    if not g["titolare"] or g.get("portiere"):
                        continue
                    r = ruoli.get(g["id"], "C")
                    n = num.get(g["id"], dict(minuti=0.0, gol=0.0, xg=0.0, assist=0.0, xa=0.0))
                    gol, ass, minuti = M._misto(n["xg"], n["gol"], M.PESO_XG), M._misto(n["xa"], n["assist"], M.PESO_XA), n["minuti"]
                    pp = num_prec.get(g["id"])
                    if pp and pp.get("minuti"):
                        gol += M.PESO_STAGIONE_PRECEDENTE * M._misto(pp["xg"], pp["gol"], M.PESO_XG)
                        ass += M.PESO_STAGIONE_PRECEDENTE * M._misto(pp["xa"], pp["assist"], M.PESO_XA)
                        minuti += M.PESO_STAGIONE_PRECEDENTE * pp["minuti"]
                    mt = M.MINUTI_DA_TITOLARE[r]
                    if presenze.get(g["id"], 0) >= 4:
                        proprio = min(90.0, n["minuti"] / presenze[g["id"]] * 1.1)
                        mt = min(90.0, max(55.0, 0.5 * M.MINUTI_DA_TITOLARE[r] + 0.5 * proprio))
                    numeri = g.get("numeri") or {}
                    righe.append(dict(
                        giornata=int(giornata), partita=f"{casa}-{trasf}",
                        gol=int(numeri.get("goals") or 0), assist=int(numeri.get("assists") or 0),
                        o_g=_attesi(q.p_gol) and _attesi(q.p_gol) * scala_g,
                        m_g=M._ristretto(gol, minuti, M.MEDIA_GOL_90[r]) * fattore * mt / 90,
                        o_a=_attesi(q.p_assist) and _attesi(q.p_assist) * scala_a,
                        m_a=M._ristretto(ass, minuti, M.MEDIA_ASSIST_90[r]) * fattore * mt / 90,
                    ))
    return righe


def verosimiglianza(righe: list[dict], peso: float, o: str, m: str, y: str) -> float:
    tot = 0.0
    for r in righe:
        p = 1 - math.exp(-(peso * r[o] + (1 - peso) * r[m]))
        tot += math.log(p) if r[y] > 0 else math.log(1 - p)
    return tot


def main() -> None:
    righe = righe_titolari()
    if not righe:
        print("Nessuna partita giocata con le quote dei giocatori in cache.")
        return
    giornate = sorted({r["giornata"] for r in righe})
    partite = sorted({(r["giornata"], r["partita"]) for r in righe})
    print(f"Giornate {', '.join(map(str, giornate))}: {len(partite)} partite, {len(righe)} titolari quotati.")
    attuale = M.PESO_QUOTE_GIOCATORI
    for nome, o, m, y in (("Gol", "o_g", "m_g", "gol"), ("Assist", "o_a", "m_a", "assist")):
        sel = [r for r in righe if r[o] is not None]
        print(f"\n{nome}: {len(sel)} titolari, {sum(r[y] > 0 for r in sel)} con almeno uno "
              f"(attesi: quote {sum(1 - math.exp(-r[o]) for r in sel):.1f}, modello {sum(1 - math.exp(-r[m]) for r in sel):.1f})")
        base = verosimiglianza(sel, attuale, o, m, y)
        for w in PESI[::2]:
            v = verosimiglianza(sel, w, o, m, y)
            print(f"  peso {w:.1f}: {v / len(sel):+.5f} a titolare ({v - base:+.2f} rispetto a {attuale})")
        per = {k: [r for r in sel if (r["giornata"], r["partita"]) == k] for k in partite}
        random.seed(1)
        migliori = sorted(
            max(PESI, key=lambda w: verosimiglianza(c, w, o, m, y))
            for c in ([r for k in random.choices(partite, k=len(partite)) for r in per[k]] for _ in range(RICAMPIONAMENTI))
        )
        n = len(migliori)
        print(f"  peso migliore: {max(PESI, key=lambda w: verosimiglianza(sel, w, o, m, y)):.2f}; "
              f"nei ricampionamenti 8 volte su 10 tra {migliori[n // 10]:.2f} e {migliori[n * 9 // 10]:.2f}")


if __name__ == "__main__":
    main()
