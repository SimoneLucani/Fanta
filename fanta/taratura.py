"""Numeri ricavati dai voti ufficiali delle stagioni passate (fanta/taratura.json, creato da strumenti/taratura.py).

Simulazione e modello li usano al posto di valori scelti a mano: di quanto si muove il voto in pagella per gol, assist,
cartellini, rigori parati e risultato (per ruolo), quanto varia il voto per tutto il resto, il voto medio di ogni
ruolo, rigori a partita, assist per gol, vantaggio del campo di casa e peso del rating FotMob.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

FILE = Path(__file__).with_name("taratura.json")
RUOLI = "PDCA"
# Effetti sul voto usati dalla simulazione (quelli che mancano per un ruolo, come i gol dei portieri, valgono 0).
EFFETTI = (
    "primo_gol", "altri_gol", "assist", "ammonizione", "espulsione", "autogol", "rigore_parato",
    "vittoria", "sconfitta", "gol_squadra", "porta_inviolata", "gol_subiti_oltre_primo",
)


@dataclass(frozen=True)
class Taratura:
    media_voto: dict[str, float]  # voto medio di ogni ruolo
    deviazione_voto: dict[str, float]  # variabilità del voto non spiegata da quello che succede in partita
    effetti: dict[str, dict[str, float]]  # ruolo -> evento -> di quanto si muove il voto
    rigori_a_partita: float  # rigori assegnati a una squadra in una partita
    rigori_parati: float  # quota dei rigori parati dal portiere
    assist_per_gol: float  # assist validi al fantacalcio per ogni gol
    fattore_casa: float  # gol segnati in casa rispetto alla media
    fattore_trasferta: float
    peso_rating: dict[str, float]  # di quanto si sposta il voto di partenza per ogni punto di rating FotMob
    scarto_rating: dict[str, float]  # rating FotMob medio del ruolo rispetto a quello di tutti i giocatori
    voti: int
    stagioni: list[str]

    @property
    def descrizione(self) -> str:
        voti = f"{self.voti:,}".replace(",", ".")
        return f"{voti} voti ufficiali delle stagioni {self.stagioni[0]} → {self.stagioni[-1]}"


def carica(percorso: Path = FILE) -> Taratura:
    d = json.loads(percorso.read_text(encoding="utf-8"))
    voto, partita, rating = d["voto"], d["partita"], d.get("rating", {})
    return Taratura(
        media_voto={r: float(voto["media_ruolo"][r]) for r in RUOLI},
        deviazione_voto={r: float(voto["deviazione"][r]) for r in RUOLI},
        effetti={r: {k: float(voto["effetti"][r].get(k, 0.0)) for k in EFFETTI} for r in RUOLI},
        rigori_a_partita=float(partita["rigori_a_partita"]),
        rigori_parati=float(partita["rigori_parati"]),
        assist_per_gol=float(partita["assist_per_gol"]),
        fattore_casa=float(partita["fattore_casa"]),
        fattore_trasferta=float(partita["fattore_trasferta"]),
        peso_rating={r: float(rating.get("peso", {}).get(r, 0.3)) for r in RUOLI},
        scarto_rating={r: float(rating.get("scarto_ruolo", {}).get(r, 0.0)) for r in RUOLI},
        voti=int(d["dati"]["voti"]),
        stagioni=list(d["dati"]["stagioni"]),
    )


TARATURA = carica()
