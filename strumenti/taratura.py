#!/usr/bin/env python3
"""Taratura del voto in pagella sui voti ufficiali delle stagioni passate.

Dai voti veri di Fantacalcio.it (dalla stagione 2021-22) e dai risultati delle partite ricava i numeri che la
simulazione usa:

- di quanto si muove il voto in pagella per gol, assist, cartellini, autogol, rigori parati e sbagliati (per ruolo);
- di quanto si muove con il risultato: vittoria, sconfitta, gol della squadra, porta inviolata, gol subiti;
- quanto varia il voto per tutto il resto, la parte che nessun dato prevede;
- voto medio per ruolo, rigori a partita, rigori parati, assist per gol, vantaggio del campo di casa;
- quanto conta il rating FotMob per il voto di partenza, per ruolo (con le statistiche FotMob delle stesse stagioni).

Poi verifica le previsioni su stagioni tenute da parte: stima sulle prime stagioni, controllo sulle ultime.

Uso, dalla cartella del progetto:

    pip install openpyxl                           # serve solo qui, non al programma
    python strumenti/taratura.py                   # scarica i dati con git in una cartella temporanea
    python strumenti/taratura.py --dati CARTELLA   # dati già scaricati
    python strumenti/taratura.py --confronta-ml    # confronta anche con il gradient boosting (serve scikit-learn)
    python strumenti/taratura.py --senza-fotmob    # salta la parte sul rating FotMob

I dati vengono dal repository pubblico github.com/LMRuggiero/storicovoti (file dei voti di Fantacalcio.it e
risultati di Serie A). I file dei voti sono per uso personale: non si copiano in questo repository, si salvano
solo i coefficienti in fanta/taratura.json.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import re
import subprocess
import sys
import tempfile
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # per usare i moduli del programma (fanta)

REPOSITORY_DATI = "https://github.com/LMRuggiero/storicovoti"
USCITA = Path(__file__).resolve().parent.parent / "fanta" / "taratura.json"
RUOLI = "PDCA"

PERSONALI = ("primo_gol", "altri_gol", "di_cui_rigore", "assist", "ammonizione", "espulsione", "autogol",
             "rigore_sbagliato", "rigore_parato")
RISULTATO = ("vittoria", "sconfitta", "gol_squadra", "porta_inviolata", "gol_subiti_oltre_primo", "casa")
VARIABILI = PERSONALI + RISULTATO

# I numeri che il programma usava prima di questa taratura (scelti a mano), per il confronto.
VECCHIE_MEDIE = {"P": 6.05, "D": 6.0, "C": 6.0, "A": 6.0}
VECCHI_EFFETTI = {
    r: {
        "primo_gol": 1.0, "altri_gol": 0.5, "assist": 0.3, "vittoria": 0.2, "sconfitta": -0.2,
        "gol_squadra": {"P": 0.0, "D": 0.0, "C": 0.05, "A": 0.1}[r],
        "porta_inviolata": {"P": 0.3, "D": 0.2, "C": 0.05, "A": 0.0}[r],
        "gol_subiti_oltre_primo": {"P": -0.5, "D": -0.2, "C": -0.05, "A": 0.0}[r],
    }
    for r in RUOLI
}
PARTITE_PESO_VOTO = 18  # quello del programma (modello.py)
PARTITE_PESO_SQUADRA = 5  # idem: forza delle squadre ristretta verso la media
PRESENZE_PESO_GOL = 5  # gol e assist a presenza del giocatore, ristretti verso la media del ruolo
PARTITE_PESO_RATING = 3  # idem: rating FotMob ristretto verso la media del ruolo
PESI_RATING = [round(0.05 * i, 2) for i in range(13)]  # pesi del rating provati: 0 - 0,6
URL_FOTMOB_STAGIONE = "https://www.fotmob.com/leagues/55/stats/serie?season={anni}"


def stagione_leggibile(s: str) -> str:
    return f"20{s[:2]}-{s[2:]}"


# --- Lettura dei dati ---------------------------------------------------------------------------------------------


def scarica(cartella: Path) -> Path:
    print(f"Scarico i dati storici da {REPOSITORY_DATI} ...", flush=True)
    subprocess.run(["git", "clone", "--depth", "1", "--quiet", REPOSITORY_DATI, str(cartella)], check=True)
    return cartella


def versione_dati(base: Path) -> str | None:
    try:
        uscita = subprocess.run(["git", "-C", str(base), "rev-parse", "--short", "HEAD"], capture_output=True,
                                text=True, check=True)
        return uscita.stdout.strip() or None
    except (OSError, subprocess.CalledProcessError):
        return None


def leggi_voti(base: Path) -> list[dict]:
    import openpyxl

    righe = []
    for f in sorted((base / "Voti_Fantacalcio").glob("*.xlsx")):
        m = re.search(r"Stagione_(\d{4})_(\d{2})_Giornata_(\d+)", f.name)
        if not m:
            continue
        stagione, giornata = m.group(1)[2:] + m.group(2), int(m.group(3))
        foglio = openpyxl.load_workbook(f, read_only=True).worksheets[0]
        squadra = None
        for riga in foglio.iter_rows(values_only=True):
            primo = riga[0]
            if isinstance(primo, str) and all(x is None for x in riga[1:]):
                testo = primo.strip()
                # Intestazione di squadra ("Atalanta"); le altre righe di solo testo sono titoli e note.
                if not testo.isupper() and "Voti" not in testo and "fantacalcio" not in testo.lower():
                    squadra = testo
                continue
            if not isinstance(primo, (int, float)) or squadra is None:
                continue
            cod, ruolo, nome, voto, gf, gs, rp, rs, rf, au, amm, esp, ass = riga[:13]
            if ruolo not in RUOLI or voto is None:  # "ALL" è l'allenatore
                continue
            testo_voto = str(voto)
            righe.append(dict(
                stagione=stagione, giornata=giornata, squadra=squadra, cod=int(cod), ruolo=ruolo, nome=str(nome).strip(),
                voto=float(testo_voto.replace("*", "").replace(",", ".")),
                ufficio="*" in testo_voto,  # "6*": senza voto in pagella, 6 d'ufficio per bonus o malus
                gf=gf or 0, gs=gs or 0, rp=rp or 0, rs=rs or 0, rf=rf or 0, au=au or 0, amm=amm or 0, esp=esp or 0,
                ass=ass or 0,
            ))
    return righe


def leggi_partite(base: Path) -> list[dict]:
    import openpyxl

    partite = []
    for f in sorted((base / "season").glob("*.xlsx")):
        foglio = openpyxl.load_workbook(f, read_only=True).worksheets[0]
        for i, riga in enumerate(foglio.iter_rows(values_only=True)):
            if i == 0 or riga[0] is None or riga[4] is None or riga[5] is None:
                continue
            giornata, _data, casa, trasferta, gol_casa, gol_trasferta, stagione = riga[:7]
            partite.append(dict(stagione=str(stagione), giornata=int(giornata), casa=casa.strip(),
                                trasferta=trasferta.strip(), gol_casa=int(gol_casa), gol_trasferta=int(gol_trasferta)))
    return partite


def unisci(voti: list[dict], partite: list[dict]) -> list[dict]:
    """Aggiunge a ogni voto avversario, campo e risultato; controlla che i gol tornino."""
    indice = {}
    for p in partite:
        indice[(p["stagione"], p["giornata"], p["casa"])] = (p["trasferta"], True, p["gol_casa"], p["gol_trasferta"])
        indice[(p["stagione"], p["giornata"], p["trasferta"])] = (p["casa"], False, p["gol_trasferta"], p["gol_casa"])
    righe = []
    for r in voti:
        trovata = indice.get((r["stagione"], r["giornata"], r["squadra"]))
        if trovata:
            r["avversario"], r["casa"], r["fatti"], r["subiti"] = trovata
            righe.append(r)
    # I gol della squadra sono quelli dei suoi giocatori (rigori compresi) più gli autogol degli avversari.
    gol, autogol, fatti = collections.Counter(), collections.Counter(), {}
    for r in righe:
        chiave = (r["stagione"], r["giornata"], r["squadra"])
        gol[chiave] += r["gf"] + r["rf"]
        autogol[(r["stagione"], r["giornata"], r["avversario"])] += r["au"]
        fatti[chiave] = r["fatti"]
    coerenti = sum(1 for k in fatti if gol[k] + autogol[k] == fatti[k])
    print(f"{len(righe)} righe unite ai risultati su {len(voti)}; gol coerenti in {coerenti} partite su {len(fatti)}")
    return righe


# --- Effetti sul voto ----------------------------------------------------------------------------------------------


def variabili(r: dict) -> list[float]:
    gol = r["gf"] + r["rf"]
    return [
        min(gol, 1), max(gol - 1, 0), r["rf"], r["ass"], r["amm"] * (1 - r["esp"]), r["esp"], r["au"], r["rs"], r["rp"],
        float(r["fatti"] > r["subiti"]), float(r["fatti"] < r["subiti"]), min(r["fatti"], 3), float(r["subiti"] == 0),
        max(r["subiti"] - 1, 0), float(r["casa"]),
    ]


def stima_effetti(righe: list[dict]) -> tuple[dict, dict[int, float]]:
    """Di quanto si muove il voto per ogni evento, per ruolo.

    Ogni voto si confronta con la media dello stesso giocatore nella stessa stagione: così l'effetto di un gol non si
    confonde con il fatto che chi segna spesso prende voti più alti in generale.
    """
    stime, residui = {}, {}
    for ruolo in RUOLI:
        indici = [i for i, r in enumerate(righe) if r["ruolo"] == ruolo and not r["ufficio"]]
        X = np.array([variabili(righe[i]) for i in indici], float)
        y = np.array([righe[i]["voto"] for i in indici])
        gruppi = collections.defaultdict(list)
        for k, i in enumerate(indici):
            gruppi[(righe[i]["stagione"], righe[i]["cod"])].append(k)
        for g in gruppi.values():
            X[g] -= X[g].mean(axis=0)
            y[g] -= y[g].mean()
        attive = [j for j in range(X.shape[1]) if np.abs(X[:, j]).sum() > 1e-9]
        coef, *_ = np.linalg.lstsq(X[:, attive], y, rcond=None)
        e = y - X[:, attive] @ coef
        varianza = float(e @ e / (len(y) - len(gruppi) - len(attive)))
        errori = np.sqrt(np.diag(varianza * np.linalg.inv(X[:, attive].T @ X[:, attive])))
        stime[ruolo] = dict(
            effetti={VARIABILI[j]: float(c) for j, c in zip(attive, coef)},
            errori={VARIABILI[j]: float(s) for j, s in zip(attive, errori)},
            varianza=varianza, voti=len(y), giocatori=len(gruppi),
        )
        for g in gruppi.values():  # residui corretti per la media del giocatore tolta
            if len(g) > 1:
                e[g] *= math.sqrt(len(g) / (len(g) - 1))
        for k, i in enumerate(indici):
            residui[i] = float(e[k])
    return stime, residui


def deviazione_latente(varianza: float) -> float:
    """Deviazione del voto "continuo" che, arrotondata al mezzo voto come in pagella, dà la varianza osservata."""
    z = np.random.default_rng(0).standard_normal(40_000)
    spostamenti = np.linspace(0, 0.5, 20, endpoint=False)[:, None]

    def varianza_arrotondata(s: float) -> float:
        return float((np.round((spostamenti + s * z) * 2) / 2).var(axis=1).mean())

    basso, alto = 0.0, math.sqrt(varianza)
    for _ in range(30):
        medio = (basso + alto) / 2
        basso, alto = (medio, alto) if varianza_arrotondata(medio) < varianza else (basso, medio)
    return (basso + alto) / 2


def compagni(righe: list[dict], residui: dict[int, float]) -> dict:
    """Quanto i voti dei compagni si muovono insieme oltre al risultato (che la simulazione già lega)."""
    per_partita = collections.defaultdict(list)
    for i, e in residui.items():
        r = righe[i]
        per_partita[(r["stagione"], r["giornata"], r["squadra"])].append(e)
    somma, coppie = 0.0, 0
    for valori in per_partita.values():
        v = np.array(valori)
        somma += (v.sum() ** 2 - (v * v).sum()) / 2
        coppie += len(v) * (len(v) - 1) // 2
    covarianza = somma / coppie
    return dict(covarianza=covarianza, correlazione=covarianza / float(np.mean([e * e for e in residui.values()])))


def medie_ruolo(righe: list[dict]) -> dict[str, float]:
    return {r: float(np.mean([x["voto"] for x in righe if x["ruolo"] == r and not x["ufficio"]])) for r in RUOLI}


def partita_tipo(righe: list[dict], partite: list[dict]) -> dict:
    fatti = {(r["stagione"], r["giornata"], r["squadra"]): r["fatti"] for r in righe}
    segnati = sum(r["rf"] for r in righe)
    tirati = segnati + sum(r["rs"] for r in righe)
    casa = float(np.mean([p["gol_casa"] for p in partite]))
    trasferta = float(np.mean([p["gol_trasferta"] for p in partite]))
    return dict(
        gol_a_partita=sum(fatti.values()) / len(fatti),
        fattore_casa=casa / ((casa + trasferta) / 2),
        fattore_trasferta=trasferta / ((casa + trasferta) / 2),
        rigori_a_partita=tirati / len(fatti),
        rigori_segnati=segnati / tirati,
        rigori_parati=sum(r["rp"] for r in righe) / tirati,
        assist_per_gol=sum(r["ass"] for r in righe) / sum(fatti.values()),
        partite=len(partite),
    )


def tassi_a_presenza(righe: list[dict]) -> dict[str, dict[str, float]]:
    tassi = {}
    for ruolo in RUOLI:
        rr = [r for r in righe if r["ruolo"] == ruolo]
        tassi[ruolo] = dict(
            gol=float(np.mean([r["gf"] + r["rf"] for r in rr])), assist=float(np.mean([r["ass"] for r in rr])),
            ammonizioni=float(np.mean([r["amm"] for r in rr])), espulsioni=float(np.mean([r["esp"] for r in rr])),
            autogol=float(np.mean([r["au"] for r in rr])), rigori_sbagliati=float(np.mean([r["rs"] for r in rr])),
            senza_voto=float(np.mean([r["ufficio"] for r in rr])),
        )
    return tassi


# --- Verifica delle previsioni -----------------------------------------------------------------------------------------


def storia(righe: list[dict], media_gol: float) -> list[dict]:
    """Per ogni voto vero, quello che si sapeva prima della partita (stagione in corso fino alla giornata prima)."""
    risultati = collections.defaultdict(list)
    for (st, g, sq), (f, s) in {(r["stagione"], r["giornata"], r["squadra"]): (r["fatti"], r["subiti"])
                                for r in righe}.items():
        risultati[(st, sq)].append((g, f, s))

    @lru_cache(maxsize=None)
    def forza(st: str, sq: str, g: int) -> tuple[float, float]:
        prima = [(f, s) for gg, f, s in risultati[(st, sq)] if gg < g]
        peso = media_gol * PARTITE_PESO_SQUADRA
        return ((sum(f for f, _ in prima) + peso) / (len(prima) + PARTITE_PESO_SQUADRA),
                (sum(s for _, s in prima) + peso) / (len(prima) + PARTITE_PESO_SQUADRA))

    per_giocatore = collections.defaultdict(list)
    for r in righe:
        per_giocatore[(r["stagione"], r["cod"])].append(r)
    esempi = []
    for rr in per_giocatore.values():
        rr.sort(key=lambda r: r["giornata"])
        voti, gol, assist, presenze = [], 0, 0, 0
        for r in rr:
            if not r["ufficio"]:
                fatti, subiti = forza(r["stagione"], r["squadra"], r["giornata"])
                avv_fatti, avv_subiti = forza(r["stagione"], r["avversario"], r["giornata"])
                esempi.append(dict(
                    stagione=r["stagione"], ruolo=r["ruolo"], voto=r["voto"], n=len(voti),
                    mv=float(np.mean(voti)) if voti else math.nan, gol=gol, assist=assist, presenze=presenze,
                    casa=r["casa"], fatti=fatti, subiti=subiti, avv_fatti=avv_fatti, avv_subiti=avv_subiti,
                ))
                voti.append(r["voto"])
            gol += r["gf"] + r["rf"]
            assist += r["ass"]
            presenze += 1
    return esempi


_K = np.arange(12)
_LOG_FATT = np.array([math.lgamma(k + 1) for k in _K])


def _poisson(lam: float) -> np.ndarray:
    return np.exp(_K * math.log(lam) - lam - _LOG_FATT)


def _effetto_risultato(e: dict, fatti: float, subiti: float) -> float:
    p = np.outer(_poisson(fatti), _poisson(subiti))
    F, S = np.meshgrid(_K, _K, indexing="ij")
    effetto = (e.get("vittoria", 0) * (F > S) + e.get("sconfitta", 0) * (F < S)
               + e.get("gol_squadra", 0) * np.minimum(F, 3) + e.get("porta_inviolata", 0) * (S == 0)
               + e.get("gol_subiti_oltre_primo", 0) * np.maximum(S - 1, 0))
    return float((p * effetto).sum())


def _effetto_personale(e: dict, gol: float, assist: float) -> float:
    return (e.get("primo_gol", 0) * (1 - math.exp(-gol)) + e.get("altri_gol", 0) * (gol - 1 + math.exp(-gol))
            + e.get("assist", 0) * assist)


def prevedi(d: dict, medie: dict, effetti: dict | None, K: float, conf: dict) -> float:
    """Voto previsto prima della partita, con la stessa logica della simulazione."""
    m = medie[d["ruolo"]]
    base = m if d["n"] == 0 else (d["mv"] * d["n"] + m * K) / (d["n"] + K)
    if effetti is None:
        return base
    e = effetti[d["ruolo"]]
    media_gol = conf["gol_a_partita"]
    casa, trasferta = (conf["fattore_casa"], conf["fattore_trasferta"])
    if not d["casa"]:
        casa, trasferta = trasferta, casa
    # Gol attesi in questa partita e nella partita di riferimento (avversario medio, campo neutro).
    fatti = d["fatti"] * d["avv_subiti"] / media_gol * casa
    subiti = d["avv_fatti"] * d["subiti"] / media_gol * trasferta
    effetto = _effetto_risultato(e, fatti, subiti) - _effetto_risultato(e, d["fatti"], d["subiti"])
    # Gol e assist del giocatore: a presenza (ristretti verso il ruolo), più o meno come i gol della squadra.
    t = conf["tassi"][d["ruolo"]]
    gol = (d["gol"] + t["gol"] * PRESENZE_PESO_GOL) / (d["presenze"] + PRESENZE_PESO_GOL)
    assist = (d["assist"] + t["assist"] * PRESENZE_PESO_GOL) / (d["presenze"] + PRESENZE_PESO_GOL)
    rapporto = fatti / d["fatti"]
    effetto += _effetto_personale(e, gol * rapporto, assist * rapporto) - _effetto_personale(e, gol, assist)
    return base + effetto


def verifica(righe: list[dict], partite: list[dict], stagioni_verifica: int, confronta_ml: bool) -> dict:
    stagioni = sorted({r["stagione"] for r in righe})
    prova, controllo = stagioni[:-stagioni_verifica], stagioni[-stagioni_verifica:]
    addestramento = [r for r in righe if r["stagione"] in prova]
    stime, _ = stima_effetti(addestramento)
    effetti = {r: stime[r]["effetti"] for r in RUOLI}
    medie = medie_ruolo(addestramento)
    conf = partita_tipo(addestramento, [p for p in partite if p["stagione"] in prova])
    conf["tassi"] = tassi_a_presenza(addestramento)

    esempi = [d for d in storia(righe, conf["gol_a_partita"]) if d["stagione"] in controllo]
    y = np.array([d["voto"] for d in esempi])
    errore_base = float(np.mean((np.array([medie[d["ruolo"]] for d in esempi]) - y) ** 2))

    def guadagno(previsioni) -> float:
        """Errore quadratico medio in meno rispetto alla sola media del ruolo, in percentuale."""
        return round(100 * (1 - float(np.mean((np.array(previsioni) - y) ** 2)) / errore_base), 2)

    risultato = dict(
        addestramento=[stagione_leggibile(s) for s in prova], verifica=[stagione_leggibile(s) for s in controllo],
        voti_verifica=len(esempi), errore_media_ruolo=round(errore_base, 4),
        media_giocatore={str(K): guadagno([prevedi(d, medie, None, K, conf) for d in esempi])
                         for K in (6, 9, 12, 15, 18, 25, 35)},
        partita_vecchi_numeri=guadagno([prevedi(d, VECCHIE_MEDIE, VECCHI_EFFETTI, PARTITE_PESO_VOTO, conf)
                                        for d in esempi]),
        partita_numeri_dai_dati=guadagno([prevedi(d, medie, effetti, PARTITE_PESO_VOTO, conf) for d in esempi]),
    )
    if confronta_ml:
        risultato["apprendimento_automatico"] = confronto_ml(righe, conf, medie, effetti, prova, controllo, guadagno)
    return risultato


def confronto_ml(righe, conf, medie, effetti, prova, controllo, guadagno) -> dict:
    """Modelli che imparano da soli dagli stessi dati (lineare e gradient boosting), sulle stesse stagioni."""
    from sklearn.ensemble import HistGradientBoostingRegressor
    from sklearn.linear_model import Ridge

    tutti = storia(righe, conf["gol_a_partita"])

    def matrice(esempi):
        X = []
        for d in esempi:
            riga = [float(d["ruolo"] == r) for r in RUOLI]
            riga += [d["n"], d["mv"], d["gol"] / max(d["presenze"], 1), d["assist"] / max(d["presenze"], 1),
                     d["fatti"], d["subiti"], d["avv_fatti"], d["avv_subiti"], float(d["casa"]),
                     prevedi(d, medie, effetti, PARTITE_PESO_VOTO, conf)]
            X.append(riga)
        return np.array(X, float)

    a = [d for d in tutti if d["stagione"] in prova]
    v = [d for d in tutti if d["stagione"] in controllo]
    Xa, Xv = matrice(a), matrice(v)
    ya = np.array([d["voto"] for d in a])

    def pulisci(X):
        mancanti = np.isnan(X)
        return np.hstack([np.where(mancanti, 0.0, X), mancanti[:, [5]].astype(float)])

    lineare = Ridge(alpha=1.0).fit(pulisci(Xa), ya)
    boosting = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=80,
                                             l2_regularization=1.0, random_state=0).fit(Xa, ya)
    return dict(lineare=guadagno(lineare.predict(pulisci(Xv))), gradient_boosting=guadagno(boosting.predict(Xv)))


# --- Rating FotMob -------------------------------------------------------------------------------------------------


def stats_fotmob(stagione: str):
    """Statistiche FotMob di una stagione passata ("2122" = 2021/2022), None se non si trovano."""
    from fanta.fonti.fotmob import LISTE, URL_STAT, leggi_stats
    from fanta.rete import ErroreRete, scarica as scarica_url

    durata = 30 * 86400  # le stagioni finite non cambiano
    try:
        pagina = scarica_url(URL_FOTMOB_STAGIONE.format(anni=f"20{stagione[:2]}%2F20{stagione[2:]}"), durata)
    except ErroreRete as e:
        print(f"  FotMob {stagione_leggibile(stagione)}: {e}")
        return None
    codici = re.findall(r"data\.fotmob\.com/stats/55/season/(\d+)/", pagina.decode("utf-8", errors="replace"))
    if not codici:
        return None
    codice = max(set(codici), key=codici.count)
    liste = {}
    for nome in LISTE:
        try:
            liste[nome] = json.loads(scarica_url(URL_STAT.format(stagione=codice, nome=nome), durata))["TopLists"][0]["StatList"]
        except (ErroreRete, KeyError, IndexError, ValueError):
            liste[nome] = []
    return leggi_stats(liste)


def _media_pesata(coppie: list[tuple[float, float]]) -> float:
    return sum(v * p for v, p in coppie) / sum(p for _, p in coppie)


def taratura_rating(righe: list[dict], medie: dict[str, float]) -> dict | None:
    """Quanto il rating FotMob dice del voto, per ruolo.

    - Scarto del rating medio di ogni ruolo dalla media di tutti i giocatori: i portieri, per esempio, hanno su FotMob
      rating più bassi degli altri, e senza questa correzione sembrerebbero tutti sotto la media.
    - Peso del rating nel voto di partenza: si prevede ogni voto di una stagione con la Media Voto fino alla giornata
      prima (come il programma, 18 partite di peso) e, come voto di partenza, la media del ruolo spostata dal rating
      FotMob della stagione prima; si sceglie il peso che sbaglia meno. Il programma usa il rating della stagione in
      corso, che dice di più sul giocatore di oggi: il peso trovato così è prudente.
    """
    from fanta.nomi import abbina, chiave_squadra

    stagioni = sorted({r["stagione"] for r in righe})
    print("Scarico le statistiche FotMob delle stesse stagioni ...", flush=True)
    stats = {st: s for st in stagioni if (s := stats_fotmob(st)) is not None}
    if len(stats) < 2:
        print("  Statistiche FotMob non disponibili: salto la parte sul rating.")
        return None

    per_giocatore = collections.defaultdict(list)
    for r in righe:
        per_giocatore[(r["stagione"], r["cod"])].append(r)
    rating = {}  # (stagione, codice) -> (rating, presenze)
    giocatori = abbinati = 0
    for (st, cod), rr in per_giocatore.items():
        if st not in stats:
            continue
        giocatori += 1
        squadra = chiave_squadra(collections.Counter(r["squadra"] for r in rr).most_common(1)[0][0])
        candidati = [s for s in stats[st].giocatori if chiave_squadra(s.squadra) == squadra]
        trovato = abbina(rr[0]["nome"], [s.nome for s in candidati])
        if trovato.indice is not None:
            abbinati += 1
            s = candidati[trovato.indice]
            if s.rating and s.presenze:
                rating[(st, cod)] = (s.rating, s.presenze)

    ruolo_di = {(r["stagione"], r["cod"]): r["ruolo"] for r in righe}
    scarti = {r: [] for r in RUOLI}
    media_stagione = {}
    for st, s in stats.items():
        media_stagione[st] = _media_pesata([(x.rating, x.presenze) for x in s.giocatori if x.rating and x.presenze])
        for ruolo in RUOLI:
            valori = [v for k, v in rating.items() if k[0] == st and ruolo_di[k] == ruolo]
            if valori:
                scarti[ruolo].append(_media_pesata(valori) - media_stagione[st])
    scarto = {r: float(np.mean(v)) for r, v in scarti.items()}

    precedente = {b: a for a, b in zip(stagioni, stagioni[1:])}
    esempi = []
    for (st, cod), rr in per_giocatore.items():
        if precedente.get(st) not in stats:
            continue  # serve la stagione prima
        prima = rating.get((precedente[st], cod))
        if prima and ruolo_di[(precedente[st], cod)] != rr[0]["ruolo"]:
            prima = None
        voti = []
        for r in sorted(rr, key=lambda r: r["giornata"]):
            if r["ufficio"]:
                continue
            ruolo = r["ruolo"]
            spostamento = None
            if prima:
                medio = media_stagione[precedente[st]] + scarto[ruolo]
                valore, presenze = prima
                ristretto = (valore * presenze + medio * PARTITE_PESO_RATING) / (presenze + PARTITE_PESO_RATING)
                spostamento = ristretto - medio
            esempi.append((ruolo, len(voti), float(np.mean(voti)) if voti else 0.0, spostamento, r["voto"]))
            voti.append(r["voto"])

    verifica, peso = {}, {}
    for ruolo in RUOLI:
        ee = [e for e in esempi if e[0] == ruolo]
        y = np.array([e[4] for e in ee])
        errore_base = float(np.mean((medie[ruolo] - y) ** 2))
        guadagni = {}
        for p in PESI_RATING:
            partenza = np.array([medie[ruolo] + (p * e[3] if e[3] is not None else 0.0) for e in ee])
            n = np.array([e[1] for e in ee])
            mv = np.array([e[2] for e in ee])
            previsione = (mv * n + partenza * PARTITE_PESO_VOTO) / (n + PARTITE_PESO_VOTO)
            guadagni[str(p)] = round(100 * (1 - float(np.mean((previsione - y) ** 2)) / errore_base), 2)
        migliore = max(PESI_RATING, key=lambda p: guadagni[str(p)])
        peso[ruolo] = migliore
        verifica[ruolo] = dict(voti=len(ee), con_rating=sum(1 for e in ee if e[3] is not None), senza_rating=guadagni["0.0"],
                               peso_migliore=guadagni[str(migliore)], per_peso=guadagni)
    return dict(scarto_ruolo=scarto, peso=peso, verifica=verifica, giocatori=giocatori, abbinati=abbinati,
                stagioni=[stagione_leggibile(s) for s in stats])


# --- Titolari e subentrati (con le partite FotMob) -------------------------------------------------------------------

PARTITE_FOTMOB = Path(__file__).resolve().parent.parent / ".cache" / "partite"
MINUTI_RITMO = 450  # minuti da titolare nella stagione per misurare il ritmo di gol e assist di un giocatore


def _stagione_fotmob(inizio: str) -> str:
    anno, mese = int(inizio[:4]), int(inizio[5:7])
    a = anno if mese >= 7 else anno - 1
    return f"{a % 100:02d}{(a + 1) % 100:02d}"


def in_campo(righe: list[dict], stime: dict, cartella: Path = PARTITE_FOTMOB) -> dict | None:
    """Titolari senza voto e subentrati, unendo i voti ufficiali a titolari e minuti delle partite FotMob in cache.

    - Quota di titolari veri (per FotMob) che restano senza voto.
    - Subentrati a voto: voto senza eventi personali con un risultato medio, peso del risultato, variabilità, e gol,
      assist e cartellini rispetto ai minuti da subentrato della simulazione al ritmo che il giocatore ha da titolare.
      Chi entra negli ultimi minuti prende voto soprattutto se fa qualcosa, e i finali di partita hanno più gol:
      per questo il ritmo dei subentrati a voto è più alto.
    """
    from fanta.modello import MINUTI_DA_SUBENTRATO
    from fanta.nomi import abbina, chiave_squadra

    stagioni = {r["stagione"] for r in righe}
    partite = {}
    for f in sorted(cartella.glob("*.json")) if cartella.is_dir() else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        if not d.get("finita") or not str(d.get("giornata", "")).isdigit():
            continue
        st = _stagione_fotmob(d["inizio"])
        if st in stagioni:
            for lato, sq in enumerate(d["squadre"]):
                partite[(st, int(d["giornata"]), chiave_squadra(sq["nome"]))] = (d, lato)
    if not partite:
        print(f"  Nessuna partita FotMob in {cartella}: salto titolari e subentrati.")
        return None

    per_squadra = collections.defaultdict(list)
    for r in righe:
        per_squadra[(r["stagione"], r["giornata"], chiave_squadra(r["squadra"]))].append(r)
    eventi = ("gf", "rf", "rs", "rp", "au", "amm", "esp", "ass")
    titolari = senza_voto = 0
    subentrati = []  # (riga del voto, minuti)
    abbinati = 0
    for chiave, (d, lato) in partite.items():
        voti = per_squadra.get(chiave)
        if not voti:
            continue
        giocatori = [g for g in d["giocatori"] if g["squadra"] == lato]
        usati = {}
        for r in voti:
            a = abbina(r["nome"], [g["nome"] for g in giocatori])
            if a.indice is not None and a.indice not in usati:
                usati[a.indice] = r
        abbinati += len(usati)
        for i, g in enumerate(giocatori):
            r = usati.get(i)
            con_voto = r is not None and (not r["ufficio"] or any(r[k] for k in eventi))
            if g["titolare"]:
                titolari += 1
                senza_voto += not con_voto
            elif con_voto and g["minuti"]:
                subentrati.append((r, float(g["minuti"])))

    # Ritmo da titolare di ogni giocatore nella stagione.
    ritmo = collections.defaultdict(lambda: np.zeros(4))  # minuti, gol, assist, cartellini
    for chiave, (d, lato) in partite.items():
        voti = per_squadra.get(chiave) or []
        giocatori = [g for g in d["giocatori"] if g["squadra"] == lato and g["titolare"]]
        for r in voti:
            a = abbina(r["nome"], [g["nome"] for g in giocatori])
            if a.indice is not None and (not r["ufficio"] or any(r[k] for k in eventi)):
                ritmo[(r["stagione"], r["cod"])] += [giocatori[a.indice]["minuti"] or 0, r["gf"] + r["rf"], r["ass"],
                                                     r["amm"] + r["esp"]]
    osservati, attesi = np.zeros(3), np.zeros(3)
    for r, _ in subentrati:
        p = ritmo[(r["stagione"], r["cod"])]
        if r["ruolo"] != "P" and p[0] >= MINUTI_RITMO:
            osservati += [r["gf"] + r["rf"], r["ass"], r["amm"] + r["esp"]]
            attesi += p[1:] / p[0] * MINUTI_DA_SUBENTRATO
    fattori = osservati / attesi

    # Voto dei subentrati: base + eventi personali (con gli effetti dei titolari) + peso * (risultato - risultato medio).
    def risultato(e: dict, r: dict) -> float:
        f, s = r["fatti"], r["subiti"]
        return (e.get("vittoria", 0) * (f > s) + e.get("sconfitta", 0) * (f < s) + e.get("gol_squadra", 0) * min(f, 3)
                + e.get("porta_inviolata", 0) * (s == 0) + e.get("gol_subiti_oltre_primo", 0) * max(s - 1, 0))

    medio = {ruolo: float(np.mean([risultato(stime[ruolo]["effetti"], r) for r in righe if r["ruolo"] == ruolo]))
             for ruolo in RUOLI}
    X, y = [], []
    for r, _ in subentrati:
        if r["ufficio"] or r["ruolo"] == "P":
            continue
        e = stime[r["ruolo"]]["effetti"]
        personale = sum(e.get(nome, 0.0) * x for nome, x in zip(VARIABILI[:len(PERSONALI)], variabili(r)))
        X.append([1.0, risultato(e, r) - medio[r["ruolo"]]])
        y.append(r["voto"] - personale)
    X, y = np.array(X), np.array(y)
    (base, peso), *_ = np.linalg.lstsq(X, y, rcond=None)
    residui = y - X @ np.array([base, peso])
    return dict(
        titolari_senza_voto=senza_voto / titolari,
        subentrati=dict(
            voto=float(base), peso_risultato=float(peso), deviazione=deviazione_latente(float(residui.var())),
            deviazione_osservata=float(residui.std()), minuti_medi=float(np.mean([m for _, m in subentrati])),
            fattori=dict(zip(("gol", "assist", "cartellini"), map(float, fattori))),
            minuti_simulazione=MINUTI_DA_SUBENTRATO,
        ),
        conteggi=dict(squadre_partita=len(partite), voti_abbinati=abbinati, titolari=titolari,
                      subentrati_a_voto=len(subentrati), subentrati_con_ritmo=int(sum(
                          1 for r, _ in subentrati if r["ruolo"] != "P"
                          and ritmo[(r["stagione"], r["cod"])][0] >= MINUTI_RITMO))),
    )


# --- Bonus atteso: gol e assist del giocatore ---------------------------------------------------------------------

# Come il programma stimava gol e assist a 90 minuti prima di questa taratura (pesi scelti a mano).
VECCHIO_BONUS = dict(
    media_gol={"D": 0.05, "C": 0.12, "A": 0.38}, media_assist={"D": 0.06, "C": 0.10, "A": 0.12},
    peso_xg=0.7, peso_xa=0.6, peso_precedente=0.0, partite_bonus=12.0,
)
PESI_XG_PROVATI = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
PESI_PRECEDENTE_PROVATI = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5)
PARTITE_BONUS_PROVATE = (6, 12, 25, 50, 100, 200, 400)


def righe_bonus(righe: list[dict], cartella: Path = PARTITE_FOTMOB) -> list[dict]:
    """Ogni presenza a voto di un giocatore di movimento, con i suoi numeri FotMob della stagione fino alla partita
    prima (minuti, gol, xG, assist, xA), quelli di tutta la stagione precedente e i suoi voti della stagione fino
    alla partita prima (come la Fanta Media di Leghe). Il bersaglio sono gol (rigori compresi) e assist del
    fantacalcio di quella partita."""
    from fanta.nomi import abbina, chiave_squadra

    per_squadra = collections.defaultdict(list)
    for r in righe:
        per_squadra[(r["stagione"], r["giornata"], chiave_squadra(r["squadra"]))].append(r)
    per_stagione = collections.defaultdict(list)
    for f in sorted(cartella.glob("*.json")) if cartella.is_dir() else []:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("campionato", 55) == 55 and d.get("finita") and str(d.get("giornata", "")).isdigit():
            per_stagione[_stagione_fotmob(d["inizio"])].append(d)

    uscita, precedente = [], {}
    for stagione in sorted(per_stagione):
        totali = collections.defaultdict(lambda: collections.defaultdict(float))
        for d in sorted(per_stagione[stagione], key=lambda d: d["inizio"]):
            giocate = []
            for lato, sq in enumerate(d["squadre"]):
                giocatori = [g for g in d["giocatori"] if g["squadra"] == lato]
                voti, usati = per_squadra.get((stagione, int(d["giornata"]), chiave_squadra(sq["nome"])), []), {}
                for v in voti:
                    a = abbina(v["nome"], [g["nome"] for g in giocatori])
                    if a.indice is not None and a.indice not in usati:
                        usati[a.indice] = v
                giocate += [(g, usati.get(i)) for i, g in enumerate(giocatori) if g.get("minuti")]
            for g, v in giocate:
                t, p = totali[g["id"]], precedente.get(g["id"], {})
                if v is not None and v["ruolo"] != "P":
                    uscita.append(dict(
                        stagione=stagione, giornata=int(d["giornata"]), ruolo=v["ruolo"], minuti=float(g["minuti"]),
                        gol=v["gf"] + v["rf"], assist=v["ass"],
                        **{f"s_{k}": t[k] for k in ("min", "pres", "gol", "xg", "ass", "xa", "amm", "esp", "voti", "bonus")},
                        **{f"p_{k}": p.get(k, 0.0) for k in ("min", "gol", "xg", "ass", "xa")},
                    ))
            for g, v in giocate:  # i numeri della partita entrano solo dopo averla prevista
                t, n = totali[g["id"]], g.get("numeri") or {}
                t["min"] += float(g["minuti"])
                t["pres"] += 1
                for k, nome in (("gol", "goals"), ("xg", "expected_goals"), ("ass", "assists"), ("xa", "expected_assists")):
                    t[k] += float(n.get(nome) or 0.0)
                if v is not None:
                    t["amm"] += v["amm"]
                    t["esp"] += v["esp"]
                    t["voti"] += 1
                    t["bonus"] += 3 * (v["gf"] + v["rf"]) + v["ass"] - 0.5 * v["amm"] - v["esp"] - 2 * v["au"] - 3 * v["rs"]
        precedente = {i: dict(t) for i, t in totali.items()}
    return uscita


def _tassi_bonus(A: dict, media_gol, media_assist, peso_xg, peso_xa, peso_precedente, partite_bonus):
    """Gol e assist a 90 minuti come li calcola il programma (modello._applica_stats e _applica_leghe)."""
    from fanta.modello import MEDIA_AUTOGOL_90, MEDIA_GIALLI_90, MEDIA_ROSSI_90, MINUTI_PESO_MEDIA

    ruolo = A["ruolo"]
    per_ruolo = lambda d: np.array([d[r] for r in ruolo])
    m = MINUTI_PESO_MEDIA

    def misto(x, reale, peso):
        return np.where(A[x] > 0, peso * A[x] + (1 - peso) * A[reale], A[reale])

    minuti = (A["s_min"] + peso_precedente * A["p_min"] + m) / 90
    gol = (misto("s_xg", "s_gol", peso_xg) + peso_precedente * misto("p_xg", "p_gol", peso_xg)
           + per_ruolo(media_gol) * m / 90) / minuti
    assist = (misto("s_xa", "s_ass", peso_xa) + peso_precedente * misto("p_xa", "p_ass", peso_xa)
              + per_ruolo(media_assist) * m / 90) / minuti
    # Fanta Media: il bonus medio dei voti presi finora pesa n / (n + partite_bonus).
    gialli = (A["s_amm"] + per_ruolo(MEDIA_GIALLI_90) * m / 90) / ((A["s_min"] + m) / 90)
    rossi = (A["s_esp"] + per_ruolo(MEDIA_ROSSI_90) * m / 90) / ((A["s_min"] + m) / 90)
    quota = np.where(A["s_pres"] > 0, A["s_min"] / np.maximum(A["s_pres"], 1), 75.0) / 90
    positivo = (3 * gol + assist) * quota
    malus = (0.5 * gialli + rossi + 2 * per_ruolo(MEDIA_AUTOGOL_90)) * quota
    n = A["s_voti"]
    bonus = (A["s_bonus"] + (positivo - malus) * partite_bonus) / (n + partite_bonus)
    scala = np.clip((bonus + malus) / np.maximum(positivo, 1e-9), 0.4, 2.5)
    scala = np.where((n > 0) & (positivo > 0.01), scala, 1.0)
    return gol * scala, assist * scala


def _punteggio_bonus(A: dict, gol, assist, sel) -> dict[str, float]:
    """Log-verosimiglianza di Poisson a presenza (più alta è meglio) e errore quadratico sul bonus 3·gol + assist."""
    lg, la = gol[sel] * A["minuti"][sel] / 90, assist[sel] * A["minuti"][sel] / 90
    yg, ya = A["gol"][sel], A["assist"][sel]
    return dict(
        gol=float(np.mean(yg * np.log(lg + 1e-12) - lg)), assist=float(np.mean(ya * np.log(la + 1e-12) - la)),
        errore_bonus=float(np.mean((3 * yg + ya - 3 * lg - la) ** 2)),
    )


def bonus(righe: list[dict], stagioni_verifica: int = 2, cartella: Path = PARTITE_FOTMOB) -> dict | None:
    """Taratura di gol e assist attesi a 90 minuti: medie di ruolo, peso di xG e xA rispetto a gol e assist reali,
    peso della stagione precedente e della Fanta Media. I pesi si scelgono sulle prime stagioni e si verificano
    sulle ultime, prevedendo ogni partita con i numeri fino a quella prima."""
    dati = righe_bonus(righe, cartella)
    if not dati:
        print(f"  Nessuna partita FotMob in {cartella}: salto il bonus.")
        return None
    A = {k: np.array([r[k] for r in dati], dtype=float) for k in dati[0] if k not in ("stagione", "ruolo")}
    A["ruolo"] = np.array([r["ruolo"] for r in dati])
    stagione = np.array([r["stagione"] for r in dati])
    stagioni = sorted(set(stagione))
    verifica_st = stagioni[-stagioni_verifica:]
    prova, controllo = ~np.isin(stagione, verifica_st), np.isin(stagione, verifica_st)

    def medie(sel):
        return ({r: float(A["gol"][sel & (A["ruolo"] == r)].sum() / A["minuti"][sel & (A["ruolo"] == r)].sum() * 90)
                 for r in "DCA"},
                {r: float(A["assist"][sel & (A["ruolo"] == r)].sum() / A["minuti"][sel & (A["ruolo"] == r)].sum() * 90)
                 for r in "DCA"})

    mg, ma = medie(prova)
    migliore = None
    for pxg in PESI_XG_PROVATI:
        for pxa in PESI_XG_PROVATI:
            for pp in PESI_PRECEDENTE_PROVATI:
                for pb in PARTITE_BONUS_PROVATE:
                    s = _punteggio_bonus(A, *_tassi_bonus(A, mg, ma, pxg, pxa, pp, pb), prova)
                    if migliore is None or s["gol"] + s["assist"] > migliore[0]:
                        migliore = (s["gol"] + s["assist"], dict(peso_xg=pxg, peso_xa=pxa, peso_precedente=pp,
                                                                  partite_bonus=float(pb)))
    pesi = migliore[1]
    vecchio = dict(VECCHIO_BONUS)
    vm = (vecchio.pop("media_gol"), vecchio.pop("media_assist"))
    solo_ruolo = (np.array([mg[r] for r in A["ruolo"]]), np.array([ma[r] for r in A["ruolo"]]))
    confronto = {
        "prima": _punteggio_bonus(A, *_tassi_bonus(A, *vm, **vecchio), controllo),
        "dopo": _punteggio_bonus(A, *_tassi_bonus(A, mg, ma, **pesi), controllo),
        "solo_media_ruolo": _punteggio_bonus(A, *solo_ruolo, controllo),
    }
    mg_tutte, ma_tutte = medie(np.ones(len(dati), dtype=bool))
    return dict(
        media_90={"gol": mg_tutte, "assist": ma_tutte},
        **pesi,
        verifica=dict(stagioni=[stagione_leggibile(s) for s in verifica_st], presenze=int(controllo.sum()), **confronto),
        presenze=len(dati),
    )


# --- Uscita --------------------------------------------------------------------------------------------------------


def _sezione_bonus(b: dict) -> dict:
    return {
        "_nota": "Gol e assist attesi a 90 minuti: medie di ruolo, peso di xG/xA rispetto a gol/assist reali, peso della "
                 "stagione precedente (frazione dei suoi minuti) e partite di peso dei numeri del programma rispetto alla "
                 "Fanta Media. Pesi scelti sulle prime stagioni, verifica sulle ultime (log-verosimiglianza a presenza: "
                 "più alta è meglio).",
        "media_90": arrotonda(b["media_90"], 4),
        "peso_xg": b["peso_xg"], "peso_xa": b["peso_xa"],
        "peso_stagione_precedente": b["peso_precedente"], "partite_peso_bonus": b["partite_bonus"],
        "presenze": b["presenze"],
        "verifica": arrotonda(b["verifica"], 5),
    }


def _stampa_bonus(b: dict) -> None:
    v = b["verifica"]
    print(f"\nBonus atteso: peso xG {b['peso_xg']}, peso xA {b['peso_xa']}, stagione precedente {b['peso_stagione_precedente']}, "
          f"Fanta Media con {b['partite_peso_bonus']:.0f} partite di peso; medie di ruolo {b['media_90']}")
    print(f"Verifica su {', '.join(v['stagioni'])} ({v['presenze']} presenze), log-verosimiglianza gol / assist, errore sul bonus:")
    for nome in ("solo_media_ruolo", "prima", "dopo"):
        x = v[nome]
        print(f"  {nome:18s} gol {x['gol']:.5f}  assist {x['assist']:.5f}  errore {x['errore_bonus']:.4f}")


def arrotonda(x, cifre: int = 3):
    if isinstance(x, dict):
        return {k: arrotonda(v, cifre) for k, v in x.items()}
    if isinstance(x, float):
        return round(x, cifre)
    return x


def main() -> None:
    parser = argparse.ArgumentParser(description="Taratura del voto in pagella sui voti delle stagioni passate.")
    parser.add_argument("--dati", type=Path, help="cartella con i dati già scaricati (Voti_Fantacalcio e season)")
    parser.add_argument("--uscita", type=Path, default=USCITA, help="file dei coefficienti (fanta/taratura.json)")
    parser.add_argument("--stagioni-verifica", type=int, default=2, help="stagioni finali tenute da parte")
    parser.add_argument("--confronta-ml", action="store_true", help="confronta con lineare e gradient boosting")
    parser.add_argument("--senza-fotmob", action="store_true", help="salta la parte sul rating FotMob")
    parser.add_argument("--solo-bonus", action="store_true",
                        help="rifà solo la sezione del bonus atteso (gol e assist) e lascia il resto di taratura.json")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as cartella:
        base = args.dati or scarica(Path(cartella) / "storicovoti")
        commit = versione_dati(base)
        print("Leggo i file dei voti (qualche minuto) ...", flush=True)
        voti, partite = leggi_voti(base), leggi_partite(base)
    righe = unisci(voti, partite)
    stagioni = sorted({r["stagione"] for r in righe})
    if args.solo_bonus:
        taratura = json.loads(args.uscita.read_text(encoding="utf-8"))
        print("Bonus atteso con le partite FotMob in cache ...", flush=True)
        risultato = bonus(righe, args.stagioni_verifica)
        if risultato:
            taratura["bonus"] = _sezione_bonus(risultato)
            args.uscita.write_text(json.dumps(taratura, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _stampa_bonus(taratura["bonus"])
        return

    stime, residui = stima_effetti(righe)
    partita = partita_tipo(righe, [p for p in partite if p["stagione"] in stagioni])
    tassi = tassi_a_presenza(righe)
    medie = medie_ruolo(righe)
    print("Verifico le previsioni sulle ultime stagioni ...", flush=True)
    controllo = verifica(righe, partite, args.stagioni_verifica, args.confronta_ml)
    rating = None if args.senza_fotmob else taratura_rating(righe, medie)
    print("Titolari e subentrati con le partite FotMob in cache ...", flush=True)
    campo = in_campo(righe, stime)
    print("Bonus atteso con le partite FotMob in cache ...", flush=True)
    risultato_bonus = bonus(righe, args.stagioni_verifica)

    taratura = {
        "_nota": "Generato da strumenti/taratura.py con i voti ufficiali delle stagioni passate: non modificare a mano.",
        "dati": {
            "fonte": f"{REPOSITORY_DATI} (voti di Fantacalcio.it e risultati di Serie A)",
            "versione": commit,
            "stagioni": [stagione_leggibile(s) for s in stagioni],
            "giornate": len({(r["stagione"], r["giornata"]) for r in righe}),
            "voti": sum(1 for r in righe if not r["ufficio"]),
            "generato": date.today().isoformat(),
        },
        "voto": {
            "media_ruolo": arrotonda(medie),
            "deviazione": {r: round(deviazione_latente(stime[r]["varianza"]), 3) for r in RUOLI},
            "deviazione_osservata": {r: round(math.sqrt(stime[r]["varianza"]), 3) for r in RUOLI},
            "effetti": {r: arrotonda(stime[r]["effetti"]) for r in RUOLI},
            "errori_standard": {r: arrotonda(stime[r]["errori"]) for r in RUOLI},
            "compagni": arrotonda(compagni(righe, residui), 4),
        },
        "partita": arrotonda(partita, 4),
        "tassi_a_presenza": arrotonda(tassi, 4),
        "verifica": controllo,
    }
    if rating:
        taratura["rating"] = {
            "_nota": "Rating FotMob: scarto della media di ogni ruolo dalla media di tutti, e peso nel voto di partenza.",
            "scarto_ruolo": arrotonda(rating["scarto_ruolo"]),
            "peso": rating["peso"],
            "giocatori_abbinati": f"{rating['abbinati']} su {rating['giocatori']}",
            "stagioni": rating["stagioni"],
            "verifica": rating["verifica"],
        }
    if campo:
        taratura["in_campo"] = {
            "_nota": "Voti ufficiali uniti a titolari e minuti delle partite FotMob: titolari senza voto e subentrati a voto"
                     " (fattori: gol, assist e cartellini rispetto ai minuti da subentrato della simulazione).",
            **arrotonda(campo, 4),
        }
    if risultato_bonus:
        taratura["bonus"] = _sezione_bonus(risultato_bonus)
    args.uscita.write_text(json.dumps(taratura, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if risultato_bonus:
        _stampa_bonus(taratura["bonus"])

    print(f"\n{taratura['dati']['voti']} voti veri, stagioni {', '.join(taratura['dati']['stagioni'])}")
    print("\nEffetto sul voto in pagella (± errore standard):")
    for nome in VARIABILI:
        celle = []
        for r in RUOLI:
            if nome in stime[r]["effetti"]:
                celle.append(f"{r} {stime[r]['effetti'][nome]:+.2f}±{stime[r]['errori'][nome]:.2f}")
        print(f"  {nome:24s} " + "   ".join(celle))
    print("\nVoto medio per ruolo:", {r: round(v, 2) for r, v in medie.items()})
    print("Variabilità non spiegata:", taratura["voto"]["deviazione"])
    print("Compagni di squadra, correlazione oltre il risultato:", taratura["voto"]["compagni"]["correlazione"])
    print("Partita tipo:", taratura["partita"])
    print(f"\nVerifica su {', '.join(controllo['verifica'])} (errore in meno rispetto alla media del ruolo):")
    print("  media del giocatore ristretta, per partite di peso:", controllo["media_giocatore"])
    print(f"  + partita, numeri di prima:  {controllo['partita_vecchi_numeri']:+.2f}%")
    print(f"  + partita, numeri dai dati:  {controllo['partita_numeri_dai_dati']:+.2f}%")
    if "apprendimento_automatico" in controllo:
        print("  apprendimento automatico:", controllo["apprendimento_automatico"])
    if rating:
        print(f"\nRating FotMob ({rating['abbinati']} giocatori-stagione abbinati su {rating['giocatori']}):")
        print("  scarto della media di ruolo:", {r: round(v, 3) for r, v in rating["scarto_ruolo"].items()})
        for r in RUOLI:
            v = rating["verifica"][r]
            print(f"  {r}: peso migliore {rating['peso'][r]} -> {v['peso_migliore']:+.2f}% (senza rating {v['senza_rating']:+.2f}%,"
                  f" {v['con_rating']} voti su {v['voti']} con il rating della stagione prima)")
    if campo:
        s = campo["subentrati"]
        print(f"\nTitolari senza voto: {campo['titolari_senza_voto']:.2%} ({campo['conteggi']['titolari']} titolari)")
        print(f"Subentrati a voto ({campo['conteggi']['subentrati_a_voto']}): voto {s['voto']:.2f}, peso del risultato"
              f" {s['peso_risultato']:.2f}, variabilità {s['deviazione']:.3f}, minuti medi {s['minuti_medi']:.1f}")
        print(f"  rispetto a {s['minuti_simulazione']} minuti al ritmo da titolare: "
              + ", ".join(f"{k} x{v:.2f}" for k, v in s["fattori"].items()))
    print(f"\nScritto {args.uscita}")


if __name__ == "__main__":
    sys.exit(main())
