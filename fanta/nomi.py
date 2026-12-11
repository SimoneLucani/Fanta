"""Abbinamento dei nomi tra fonti diverse.

La rosa usa i nomi del listone di Leghe Fantacalcio (es. "Martinez Jo.", "Kamara H."),
SOS Fanta usa nomi simili, FotMob usa nome e cognome completi (es. "Josep Martínez").
Gli abbinamenti si cercano sempre tra i giocatori della stessa squadra.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass


def normalizza(testo: str) -> str:
    testo = unicodedata.normalize("NFKD", testo)
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    testo = testo.lower()
    for lettera, sostituta in {"ø": "o", "ł": "l", "ß": "ss", "ð": "d", "đ": "d", "þ": "th", "æ": "ae", "ı": "i"}.items():
        testo = testo.replace(lettera, sostituta)
    testo = re.sub(r"[-'’`]", " ", testo)
    testo = re.sub(r"[^a-z0-9. ]", "", testo)
    return re.sub(r"\s+", " ", testo).strip()


ALIAS_SQUADRE = {
    "internazionale": "inter",
    "fc internazionale": "inter",
    "hellas verona": "verona",
    "ac milan": "milan",
    "as roma": "roma",
    "ss lazio": "lazio",
    "ssc napoli": "napoli",
    "juve": "juventus",
    "atalanta bc": "atalanta",
    "ac monza": "monza",
    "inter milan": "inter",
    "inter milano": "inter",
    "milan ac": "milan",
    "roma as": "roma",
    "napoli ssc": "napoli",
    "verona hellas": "verona",
}

# Parole che non distinguono una squadra dall'altra (es. "US Lecce", "Genoa CFC", "Parma Calcio 1913").
PAROLE_GENERICHE = {"fc", "ac", "as", "ss", "ssc", "us", "bc", "cfc", "acf", "afc", "sc", "calcio", "1907", "1913", "1919"}


def chiave_squadra(nome: str) -> str:
    n = normalizza(nome).replace(".", "")
    if n in ALIAS_SQUADRE:
        return ALIAS_SQUADRE[n]
    n = " ".join(t for t in n.split() if t not in PAROLE_GENERICHE) or n
    return ALIAS_SQUADRE.get(n, n)


def _scomponi(nome: str) -> tuple[list[str], list[str]]:
    """Divide un nome in parole intere e iniziali (le parti che finiscono con un punto)."""
    parole, iniziali = [], []
    for t in normalizza(nome).split():
        if t.endswith("."):
            # "F.P." sono due iniziali, "Jo." una sola
            iniziali.extend(x for x in t.split(".") if x)
        else:
            parole.append(t)
    return parole, iniziali


def _iniziale_ok(iniziale: str, restanti: list[str]) -> bool:
    """'jo' va bene per "Josep"; 'hj' per "Hamed Junior" o, in mancanza d'altro, per "Hamed"."""
    if any(r.startswith(iniziale) for r in restanti):
        return True
    lettere = "".join(r[0] for r in restanti if r)
    return iniziale in lettere or iniziale[0] in lettere


def _iniziali_ok(iniziali: list[str], restanti: list[str]) -> bool | None:
    """True se le iniziali corrispondono, False se contraddicono, None se non c'è niente con cui confrontarle."""
    if not iniziali:
        return True
    if not restanti:
        return None
    return all(_iniziale_ok(i, restanti) for i in iniziali)


def _punteggio(nome: str, candidato: str) -> float:
    if normalizza(nome).replace(".", "") == normalizza(candidato).replace(".", ""):
        return 100.0

    parole, iniziali = _scomponi(nome)
    parole_c, iniziali_c = _scomponi(candidato)
    if parole and all(p in parole_c for p in parole):
        esito = _iniziali_ok(iniziali, [t for t in parole_c if t not in parole])
        if esito is None:  # es. listone "Ederson D.S.", fonte "Ederson"
            return 45.0 + 5 * len(parole)
        return 50.0 + 5 * len(parole) + 3 * len(iniziali) if esito else 0.0

    # Caso inverso: il candidato ha meno parole del nome (es. nome "Lautaro Martinez", candidato "Martinez L.").
    if parole_c and all(p in parole for p in parole_c):
        esito = _iniziali_ok(iniziali_c, [t for t in parole if t not in parole_c])
        if esito is False:  # "Martinez Jo." non è "Lautaro Martinez"
            return 0.0
        return 40.0 + 5 * len(parole_c) + (3 * len(iniziali_c) if esito else 0)

    # Cognome in comune solo in parte (es. listone "Floriani Mussolini", FotMob "Romano Floriani").
    comuni = [p for p in parole if len(p) >= 3 and p in parole_c]
    if comuni:
        return 20.0 + 5 * len(comuni) if _iniziali_ok(iniziali, [t for t in parole_c if t not in comuni]) is not False else 0.0

    # Ultima possibilità: somiglianza tra stringhe, per piccole differenze di grafia.
    a = "".join(parole)
    confronti = ["".join(parole_c[j:]) for j in range(len(parole_c))] + parole_c  # "Delprato" ~ "Del Prato"
    migliore = max((difflib.SequenceMatcher(None, a, c).ratio() for c in confronti), default=0.0)
    return 35.0 * migliore if migliore >= 0.85 else 0.0


@dataclass
class Abbinamento:
    indice: int | None
    ambigui: list[int]


def abbina(nome: str, candidati: list[str]) -> Abbinamento:
    """Trova tra `candidati` il nome che corrisponde a `nome`. Se due candidati sono a pari merito, è ambiguo."""
    punteggi = [(_punteggio(nome, c), i) for i, c in enumerate(candidati)]
    punteggi = sorted((p for p in punteggi if p[0] > 0), reverse=True)
    if not punteggi:
        return Abbinamento(None, [])
    migliore = punteggi[0][0]
    pari = [i for p, i in punteggi if p == migliore]
    if len(pari) > 1:
        return Abbinamento(None, pari)
    return Abbinamento(pari[0], [])


def punteggio_migliore(nome: str, candidati: list[str]) -> float:
    """Quanto bene `nome` corrisponde al candidato più simile (0 = a nessuno)."""
    return max((_punteggio(nome, c) for c in candidati), default=0.0)
