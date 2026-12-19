#!/usr/bin/env python3
"""Taratura del modello tattico delle partite sulle stagioni passate di Serie A (dati FotMob).

Per ogni partita delle stagioni passate ricostruisce i numeri delle due squadre fino al giorno prima (partite già
giocate della stagione e stagione precedente, come fa il programma) e stima un modello di Poisson per i gol di
ogni squadra. Poi lo verifica: per ogni stagione di prova si stima il modello solo sulle stagioni precedenti e
si confrontano le previsioni con quelle della formula usata prima (gol e xG della stagione in corso) e, se si
indica il file, con le quote dei bookmaker.

Uso, dalla cartella del progetto:

    python strumenti/tattica.py                       # dalla stagione 2020/2021 all'ultima conclusa
    python strumenti/tattica.py --quote Matches.csv   # confronto anche con le quote dei bookmaker

Le partite si scaricano dalle pagine pubbliche di FotMob, una volta sola (la prima volta servono 15-20 minuti),
e restano nella cache del programma (.cache/partite). Il file delle quote è Matches.csv del repository pubblico
github.com/xgabora/Club-Football-Match-Data-2000-2025 (quote di football-data.co.uk). Nel repository si salvano solo
i coefficienti, in fanta/tattica.json, non i dati.
"""

from __future__ import annotations

import argparse
import csv
import math
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # per usare i moduli del programma (fanta)

from fanta.fonti.partite import calendario, partite_giocate, stagioni  # noqa: E402
from fanta.fonti.quote import gol_attesi as gol_da_quote  # noqa: E402
from fanta.nomi import chiave_squadra  # noqa: E402
from fanta.tattica import (  # noqa: E402
    GRANDEZZE, Parametri, Stimatore, caratteristiche, numeri, media_lega,
)

USCITA = Path(__file__).resolve().parent.parent / "fanta" / "tattica.json"
PRIMA_STAGIONE = "2020/2021"  # FotMob ha gli xG di ogni tiro dalla stagione 2020/2021 in poi

# Scelti confrontando le varianti sulle stagioni passate (vedi README): media di ogni grandezza di tutta la stagione
# (senza calo per le partite più vecchie), stagione precedente pari a 8 partite, regolarizzazione 0,3.
EMIVITA = 1000.0  # in pratica nessun calo: tutte le partite della stagione contano uguale
PESO_PRIOR = 8.0  # la stagione precedente vale 8 partite
RITORNO = 1.0
PESO_PRIOR_LEGA = 60.0  # la media di lega della stagione precedente vale 60 squadre-partita (3 giornate)
# Correzione del livello gol con i gol veri della stagione: (gol veri + 200) / (gol previsti + 200) sulle partite già
# giocate. Provata con 50, 100, 200 e 400 su 2024/25, 2025/26 e 2026/27 (README, «La Serie A di quest'anno segna di
# più»): 200 è neutra nelle due stagioni concluse e migliora la stagione in corso, che segna il 28% in più.
FIDUCIA_LIVELLO = 200.0
ALPHA = 0.3  # regolarizzazione (come in scikit-learn: alpha/2 * somma dei coefficienti standardizzati al quadrato)
CARATTERISTICHE = [
    "casa", "livello",
    # quello che crea la squadra (a_) e quello che concede l'avversaria (d_)
    "a_gol", "d_gol", "a_npxg", "d_npxg", "a_rigori", "d_rigori", "a_grandi_occasioni", "d_grandi_occasioni",
    "a_tiri_area", "d_tiri_area", "a_tocchi_area", "d_tocchi_area",
    # stile della squadra (sT_) e dell'avversaria (sO_): possesso, pressing, campo occupato, duelli aerei
    "sT_possesso", "sO_possesso", "sT_ppda", "sO_ppda", "sT_campo", "sO_campo", "sT_aerei", "sO_aerei",
]
# La formula usata prima (fanta/modello.py fino a questa versione), per il confronto.
VECCHIO_PESO_XG, VECCHIE_PARTITE_PESO, VECCHIO_CASA, VECCHIO_FUORI = 0.5, 5, 1.0761, 0.9239
STAGIONI_PROVA = 2  # le ultime stagioni concluse tenute da parte (più quella in corso)
MAX_GOL = 10


def nome_breve(stagione: str) -> str:
    return stagione.replace("/", "-")


# --- Dati -----------------------------------------------------------------------------------------------------------


def carica_stagioni(prima: str) -> tuple[list[str], dict[str, list[dict]]]:
    """Le partite giocate di ogni stagione da `prima` a quella in corso (in ordine di inizio)."""
    elenco = stagioni()
    in_corso = elenco[0]
    scelte = [s for s in reversed(elenco) if s >= prima]
    partite = {}
    for s in scelte:
        print(f"Partite {s}...", flush=True)
        incontri = calendario(None if s == in_corso else s)
        giocate = partite_giocate(incontri)
        giocate.sort(key=lambda p: p.get("inizio") or "")
        partite[s] = giocate
        print(f"  {len(giocate)} partite giocate su {len(incontri)} in calendario", flush=True)
    return scelte, partite


def fattore_neopromosse(stagioni_note: list[str], partite: dict[str, list[dict]]) -> dict[str, dict[str, float]]:
    """Numeri tipici delle neopromosse nella prima stagione, rispetto alla media della lega."""
    rapporti: dict[tuple[str, str], list[float]] = {}
    for prec, s in zip(stagioni_note, stagioni_note[1:]):
        prima = {chiave_squadra(sq["nome"]) for p in partite[prec] for sq in p["squadre"]}
        valori: dict[str, dict[str, list[dict]]] = {}
        tutte: list[dict] = []
        for p in partite[s]:
            for lato in (0, 1):
                a, b = numeri(p, lato), numeri(p, 1 - lato)
                tutte.append(a)
                k = chiave_squadra(p["squadre"][lato]["nome"])
                if k not in prima:
                    valori.setdefault(k, {"fatti": [], "subiti": []})
                    valori[k]["fatti"].append(a)
                    valori[k]["subiti"].append(b)
        lega = {g: np.nanmean([x[g] for x in tutte]) for g in GRANDEZZE}
        for d in valori.values():
            for lato in ("fatti", "subiti"):
                for g in GRANDEZZE:
                    m = np.nanmean([x[g] for x in d[lato]]) if any(not math.isnan(x[g]) for x in d[lato]) else math.nan
                    if not math.isnan(m) and lega[g] > 0:
                        rapporti.setdefault((lato, g), []).append(m / lega[g])
    fattori: dict[str, dict[str, float]] = {"fatti": {}, "subiti": {}}
    for (lato, g), v in rapporti.items():
        fattori[lato][g] = round(float(np.mean(v)), 4)
    return fattori


def esempi(stagione: str, precedente: list[dict], partite: list[dict], par: Parametri) -> list[dict]:
    """Per ogni partita della stagione, le caratteristiche delle due squadre prima della partita."""
    st = Stimatore(precedente, par, chiave=chiave_squadra)
    righe = []
    vecchia = {}  # squadra -> [gol fatti, gol subiti, xg fatti, xg subiti, partite]
    lega = [0.0, 0.0, 0]  # gol, xg, squadre-partita
    for p in partite:
        nomi = [p["squadre"][0]["nome"], p["squadre"][1]["nome"]]
        rif = st.riferimento
        stime = [st.stima(n, rif) for n in nomi]
        livello = rif["gol"]
        media_gol = lega[0] / lega[2] if lega[2] and lega[0] > 0 else 1.35
        media_xg = lega[1] / lega[2] if lega[2] else 0.0
        for lato in (0, 1):
            T, O = stime[lato], stime[1 - lato]
            c = caratteristiche(T, O, 1.0 if lato == 0 else 0.0, rif, livello)
            # formula usata prima: solo stagione in corso, gol e xG a metà, verso la media con 5 partite
            def forza(k, attacco):
                v = vecchia.get(k)
                if not v or not v[4] or media_gol <= 0:
                    return 1.0
                valore = (v[0] if attacco else v[1]) / v[4] / media_gol
                if media_xg > 0:
                    valore = (1 - VECCHIO_PESO_XG) * valore + VECCHIO_PESO_XG * (v[2] if attacco else v[3]) / v[4] / media_xg
                w = v[4] / (v[4] + VECCHIE_PARTITE_PESO)
                return w * valore + (1 - w)
            kt, ko = chiave_squadra(nomi[lato]), chiave_squadra(nomi[1 - lato])
            precedente_formula = media_gol * forza(kt, True) * forza(ko, False) * (VECCHIO_CASA if lato == 0 else VECCHIO_FUORI)
            righe.append(dict(stagione=stagione, id=p["id"], lato=lato, inizio=p.get("inizio"), nomi=nomi,
                              gol=float(p["squadre"][lato]["gol"]), caratteristiche=c, formula_precedente=precedente_formula))
        st.aggiungi(p)
        for lato in (0, 1):
            a, b = numeri(p, lato), numeri(p, 1 - lato)
            v = vecchia.setdefault(chiave_squadra(nomi[lato]), [0.0, 0.0, 0.0, 0.0, 0])
            v[0] += a["gol"]; v[1] += b["gol"]; v[2] += a["xg"]; v[3] += b["xg"]; v[4] += 1
            lega[0] += a["gol"]; lega[1] += a["xg"]; lega[2] += 1
    return righe


# --- Modello ----------------------------------------------------------------------------------------------------------


def adatta(X: np.ndarray, y: np.ndarray, alpha: float) -> tuple[float, np.ndarray]:
    """Regressione di Poisson con penalità L2 sui coefficienti standardizzati (metodo di Newton)."""
    mu, sd = X.mean(0), X.std(0) + 1e-12
    A = np.column_stack([np.ones(len(X)), (X - mu) / sd])
    n, k = A.shape
    w = np.zeros(k)
    w[0] = math.log(max(y.mean(), 1e-6))
    pen = alpha * np.eye(k)
    pen[0, 0] = 0.0
    for _ in range(100):
        lam = np.exp(A @ w)
        gradiente = A.T @ (lam - y) / n + pen @ w
        hessiana = (A.T * lam) @ A / n + pen
        passo = np.linalg.solve(hessiana, gradiente)
        w -= passo
        if np.max(np.abs(passo)) < 1e-10:
            break
    coef = w[1:] / sd
    return float(w[0] - coef @ mu), coef


def matrice(X: list[dict], nomi: list[str]) -> np.ndarray:
    return np.array([[c[n] for n in nomi] for c in X])


# --- Verifica -----------------------------------------------------------------------------------------------------------


def _poisson(lam: float) -> np.ndarray:
    k = np.arange(MAX_GOL + 1)
    return np.exp(k * math.log(lam) - lam - np.array([math.lgamma(x + 1) for x in k]))


def metriche(gol: np.ndarray, lam: np.ndarray) -> dict:
    """gol e lam: [partita, lato]. Log-verosimiglianza dei gol, RPS dell'1X2, Brier di porta inviolata e over 2,5."""
    ll, rps, cs, over = [], [], [], []
    for (a, b), (lc, lt) in zip(gol.astype(int), np.maximum(lam, 0.01)):
        pc, pt = _poisson(lc), _poisson(lt)
        m = np.outer(pc, pt)
        p1, px, p2 = np.tril(m, -1).sum(), np.trace(m), np.triu(m, 1).sum()
        o = [a > b, a == b, a < b]
        rps.append(((p1 - o[0]) ** 2 + (p1 + px - o[0] - o[1]) ** 2) / 2)
        ll.append(math.log(pc[min(a, MAX_GOL)]) + math.log(pt[min(b, MAX_GOL)]))
        cs.extend([(pt[0] - (b == 0)) ** 2, (pc[0] - (a == 0)) ** 2])
        tot = np.add.outer(np.arange(MAX_GOL + 1), np.arange(MAX_GOL + 1))
        over.append((m[tot > 2.5].sum() - (a + b > 2.5)) ** 2)
    return dict(partite=len(gol), log_verosimiglianza=round(float(np.mean(ll)) / 2, 4), rps=round(float(np.mean(rps)), 4),
                brier_porta_inviolata=round(float(np.mean(cs)), 4), brier_over=round(float(np.mean(over)), 4),
                gol_previsti=round(float(np.mean(lam)), 3), gol_veri=round(float(np.mean(gol)), 3))


def leggi_quote(file: Path) -> dict:
    """Probabilità 1X2 e Over 2,5 senza margine delle partite di Serie A, per (data, casa, trasferta)."""
    quote = {}
    with open(file, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("Division") != "I1":
                continue
            try:
                inv = [1 / float(r["OddHome"]), 1 / float(r["OddDraw"]), 1 / float(r["OddAway"])]
            except (ValueError, ZeroDivisionError):
                continue
            p = [x / sum(inv) for x in inv]
            try:
                over = (1 / float(r["Over25"])) / (1 / float(r["Over25"]) + 1 / float(r["Under25"]))
            except (ValueError, ZeroDivisionError):
                over = None
            quote[(r["MatchDate"], chiave_squadra(r["HomeTeam"]), chiave_squadra(r["AwayTeam"]))] = (*p, over)
    return quote


def gol_quote(quote: dict, riga: dict) -> tuple[float, float] | None:
    inizio = datetime.fromisoformat(riga["inizio"].replace("Z", "+00:00"))
    c, t = chiave_squadra(riga["nomi"][0]), chiave_squadra(riga["nomi"][1])
    for delta in (0, -1, 1):
        q = quote.get(((inizio + timedelta(days=delta)).strftime("%Y-%m-%d"), c, t))
        if q:
            return gol_da_quote(q[0], q[1], q[2], q[3], 2.5 if q[3] is not None else None)
    return None


def ricalibra(lam: np.ndarray, gol: np.ndarray, fiducia: float = FIDUCIA_LIVELLO) -> np.ndarray:
    """Previsioni [partita, lato] corrette, partita per partita, con i gol veri delle partite precedenti della stagione."""
    out = lam.copy()
    previsti = veri = 0.0
    for i in range(len(lam)):
        out[i] = lam[i] * (veri + fiducia) / (previsti + fiducia)
        previsti += float(lam[i].sum())
        veri += float(gol[i].sum())
    return out


def coppie(righe: list[dict]) -> list[tuple[dict, dict]]:
    """Le due righe (casa, trasferta) di ogni partita."""
    return list(zip(righe[0::2], righe[1::2]))


def verifica(per_stagione: dict[str, list[dict]], ordine: list[str], prove: list[str], quote: dict | None) -> dict:
    risultato = {}
    for s in prove:
        addestramento = [r for x in ordine[:ordine.index(s)] for r in per_stagione.get(x, [])]
        intercetta, coef = adatta(matrice([r["caratteristiche"] for r in addestramento], CARATTERISTICHE),
                                  np.array([r["gol"] for r in addestramento]), ALPHA)
        partite = coppie(per_stagione[s])
        gol = np.array([[a["gol"], b["gol"]] for a, b in partite])
        modello = np.exp(intercetta + matrice([r["caratteristiche"] for a, b in partite for r in (a, b)], CARATTERISTICHE) @ coef)
        modello = modello.reshape(-1, 2)
        prima = np.array([[a["formula_precedente"], b["formula_precedente"]] for a, b in partite])
        r = {"formula_precedente": metriche(gol, prima), "modello_tattico": metriche(gol, modello),
             "modello_tattico_corretto": metriche(gol, ricalibra(modello, gol))}
        if quote:
            lq = [gol_quote(quote, a) for a, _ in partite]
            ok = np.array([x is not None for x in lq])
            if ok.mean() > 0.9:
                lq = np.array([x for x in lq if x is not None])
                r["con_quote"] = {"partite": int(ok.sum()), "quote": metriche(gol[ok], lq),
                                  "formula_precedente": metriche(gol[ok], prima[ok]),
                                  "modello_tattico": metriche(gol[ok], modello[ok])}
                for w in (0.6, 0.7, 0.8, 0.9):
                    r["con_quote"][f"quote_{w}_modello"] = metriche(gol[ok], w * lq + (1 - w) * modello[ok])
                    r["con_quote"][f"quote_{w}_formula_precedente"] = metriche(gol[ok], w * lq + (1 - w) * prima[ok])
        risultato[nome_breve(s)] = r
    return risultato


def main() -> int:
    parser = argparse.ArgumentParser(description="Taratura del modello tattico delle partite sulle stagioni passate.")
    parser.add_argument("--prima", default=PRIMA_STAGIONE, help="prima stagione da usare (es. 2020/2021)")
    parser.add_argument("--quote", type=Path, help="Matches.csv di xgabora/Club-Football-Match-Data-2000-2025")
    parser.add_argument("--uscita", type=Path, default=USCITA, help="file dei coefficienti (fanta/tattica.json)")
    args = parser.parse_args()

    ordine, partite = carica_stagioni(args.prima)
    in_corso, concluse = ordine[-1], ordine[:-1]
    neo = fattore_neopromosse(concluse, partite)
    par = Parametri(emivita=EMIVITA, peso_prior=PESO_PRIOR, ritorno=RITORNO, peso_prior_lega=PESO_PRIOR_LEGA, fattore_neo=neo)
    per_stagione = {}
    for prec, s in zip(ordine, ordine[1:]):
        per_stagione[s] = esempi(s, partite[prec], partite[s], par)
    stagioni_modello = ordine[1:]  # la prima serve solo da stagione precedente

    quote = leggi_quote(args.quote) if args.quote else None
    prove = concluse[-STAGIONI_PROVA:] + [in_corso]
    controllo = verifica(per_stagione, stagioni_modello, prove, quote)

    # Modello finale: tutte le stagioni concluse (la prima esclusa).
    tutte = [r for s in concluse[1:] for r in per_stagione[s]]
    X = matrice([r["caratteristiche"] for r in tutte], CARATTERISTICHE)
    intercetta, coef = adatta(X, np.array([r["gol"] for r in tutte]), ALPHA)
    uscita = {
        "_nota": "Modello tattico delle partite: gol attesi = exp(intercetta + somma coefficiente x caratteristica). "
                 "a_x = log(quanto la squadra fa di x / media di lega), d_x = log(quanto l'avversaria concede di x / media).",
        "dati": {
            "fonte": "FotMob, pagine pubbliche delle partite di Serie A",
            "stagioni": [nome_breve(s) for s in concluse[1:]],
            "partite": len(tutte) // 2,
            "generato": date.today().isoformat(),
        },
        "stime": {"emivita": EMIVITA, "peso_prior": PESO_PRIOR, "ritorno": RITORNO, "peso_prior_lega": PESO_PRIOR_LEGA,
                  "fiducia_livello": FIDUCIA_LIVELLO, "fattore_neo": neo},
        "modello": {"intercetta": round(intercetta, 5), "alpha": ALPHA,
                    "coefficienti": {n: round(float(c), 5) for n, c in zip(CARATTERISTICHE, coef)}},
        "verifica": controllo,
    }
    args.uscita.write_text(json.dumps(uscita, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"\nModello stimato su {uscita['dati']['partite']} partite ({', '.join(uscita['dati']['stagioni'])}):")
    for n, c in uscita["modello"]["coefficienti"].items():
        print(f"  {n:22s} {c:+.3f}")
    print("\nVerifica (stagioni tenute da parte; log-verosimiglianza più alta = meglio, RPS e Brier più bassi = meglio):")
    for s, r in controllo.items():
        print(f"  {s}:")
        for nome in ("formula_precedente", "modello_tattico", "modello_tattico_corretto"):
            print(f"    {nome:22s} {r[nome]}")
        if "con_quote" in r:
            for nome, m in r["con_quote"].items():
                if nome != "partite":
                    print(f"    {nome:34s} {m}")
    print(f"\nScritto {args.uscita}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
