"""Numeri ricavati dai voti ufficiali delle stagioni passate (fanta/taratura.json, creato da strumenti/taratura.py).

Simulazione e modello li usano al posto di valori scelti a mano: di quanto si muove il voto in pagella per gol, assist,
cartellini, rigori parati e risultato (per ruolo), quanto varia il voto per tutto il resto, il voto medio di ogni
ruolo, rigori a partita, assist per gol, vantaggio del campo di casa e peso del rating FotMob. Con le partite FotMob
delle stesse stagioni anche quanti titolari restano senza voto, come vanno i subentrati a voto (voto, gol, assist,
cartellini) e come stimare gol e assist attesi (medie di ruolo, peso di xG e xA, della stagione precedente e della
Fanta Media).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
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
    # Titolari e subentrati (sezione "in_campo"; senza, i valori scelti a mano di prima).
    titolari_senza_voto: float = 0.02  # titolari veri che restano senza voto (infortunio nei primi minuti, ...)
    voto_subentrato: float = 6.0  # voto di chi entra e prende voto, senza eventi personali e con un risultato medio
    deviazione_subentrato: float = 0.25
    peso_risultato_subentrato: float = 0.5  # chi entra a partita in corso risente meno del risultato
    # Gol, assist e cartellini di chi entra a voto rispetto ai minuti da subentrato al ritmo che ha da titolare.
    fattori_subentrato: dict[str, float] = field(default_factory=lambda: {"gol": 1.0, "assist": 1.0, "cartellini": 1.0})
    # Gol e assist attesi a 90 minuti (sezione "bonus"; senza, i valori scelti a mano di prima).
    media_gol_90: dict[str, float] = field(default_factory=lambda: {"P": 0.0, "D": 0.05, "C": 0.12, "A": 0.38})
    media_assist_90: dict[str, float] = field(default_factory=lambda: {"P": 0.005, "D": 0.06, "C": 0.10, "A": 0.12})
    peso_xg: float = 0.7  # quanto contano gli xG rispetto ai gol già fatti
    peso_xa: float = 0.6  # idem, xA rispetto agli assist
    peso_stagione_precedente: float = 0.0  # frazione dei minuti della stagione precedente che entra nella stima
    partite_peso_bonus: float = 12.0  # partite di peso della stima dalle occasioni rispetto alla Fanta Media di Leghe

    @property
    def descrizione(self) -> str:
        voti = f"{self.voti:,}".replace(",", ".")
        return f"{voti} voti ufficiali delle stagioni {self.stagioni[0]} → {self.stagioni[-1]}"


def carica(percorso: Path = FILE) -> Taratura:
    d = json.loads(percorso.read_text(encoding="utf-8"))
    voto, partita, rating = d["voto"], d["partita"], d.get("rating", {})
    campo = d.get("in_campo")
    extra = {}
    if campo:
        sub = campo["subentrati"]
        extra = dict(
            titolari_senza_voto=float(campo["titolari_senza_voto"]),
            voto_subentrato=float(sub["voto"]),
            deviazione_subentrato=float(sub["deviazione"]),
            peso_risultato_subentrato=float(sub["peso_risultato"]),
            fattori_subentrato={k: float(sub["fattori"][k]) for k in ("gol", "assist", "cartellini")},
        )
    b = d.get("bonus")
    if b:
        extra.update(
            media_gol_90={"P": 0.0, **{r: float(v) for r, v in b["media_90"]["gol"].items()}},
            media_assist_90={"P": 0.005, **{r: float(v) for r, v in b["media_90"]["assist"].items()}},
            peso_xg=float(b["peso_xg"]),
            peso_xa=float(b["peso_xa"]),
            peso_stagione_precedente=float(b["peso_stagione_precedente"]),
            partite_peso_bonus=float(b["partite_peso_bonus"]),
        )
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
        **extra,
    )


TARATURA = carica()
