"""Lettura della rosa (rosa.json) e delle regole della lega (lega.json)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

RUOLI = ("P", "D", "C", "A")


@dataclass
class GiocatoreRosa:
    nome: str
    ruolo: str  # P, D, C, A
    squadra: str
    nome_sosfanta: str | None = None  # facoltativi: servono solo se l'abbinamento automatico sbaglia
    nome_fotmob: str | None = None


@dataclass
class Regole:
    moduli: list[tuple[int, int, int]]  # (difensori, centrocampisti, attaccanti)
    bonus_gol: dict[str, float]
    bonus_assist: float
    malus_ammonizione: float
    malus_espulsione: float
    malus_gol_subito: float
    bonus_porta_inviolata: float
    modificatore_attivo: bool
    modificatore_difensori_minimi: int
    modificatore_fasce: list[tuple[float, float]]  # (media minima, punti), dalla più alta
    switch_massimo: int


def leggi_rosa(percorso: Path) -> list[GiocatoreRosa]:
    dati = json.loads(Path(percorso).read_text(encoding="utf-8"))
    rosa = []
    for ruolo in RUOLI:
        for voce in dati.get(ruolo, []):
            if isinstance(voce, str):
                raise ValueError(
                    f"In {percorso}, '{voce}' deve indicare anche la squadra, così: "
                    f'{{"nome": "{voce}", "squadra": "..."}}'
                )
            rosa.append(
                GiocatoreRosa(
                    nome=voce["nome"],
                    ruolo=ruolo,
                    squadra=voce["squadra"],
                    nome_sosfanta=voce.get("nome_sosfanta"),
                    nome_fotmob=voce.get("nome_fotmob"),
                )
            )
    sconosciuti = set(dati) - set(RUOLI) - {k for k in dati if k.startswith("_")}
    if sconosciuti:
        raise ValueError(f"In {percorso} ci sono sezioni sconosciute: {sorted(sconosciuti)}. Usa P, D, C, A.")
    return rosa


def leggi_regole(percorso: Path) -> Regole:
    dati = json.loads(Path(percorso).read_text(encoding="utf-8"))
    moduli = []
    for m in dati["moduli"]:
        d, c, a = (int(x) for x in m.split("-"))
        if d + c + a != 10:
            raise ValueError(f"Il modulo {m} non ha 10 giocatori di movimento.")
        moduli.append((d, c, a))
    b = dati["bonus"]
    mod = dati.get("modificatore_difesa", {})
    fasce = sorted(((f["da"], f["punti"]) for f in mod.get("fasce", [])), reverse=True)
    return Regole(
        moduli=moduli,
        bonus_gol={r: float(b["gol"][r]) for r in RUOLI},
        bonus_assist=float(b["assist"]),
        malus_ammonizione=float(b["ammonizione"]),
        malus_espulsione=float(b["espulsione"]),
        malus_gol_subito=float(b["gol_subito_portiere"]),
        bonus_porta_inviolata=float(b.get("porta_inviolata", 0)),
        modificatore_attivo=bool(mod.get("attivo", False)),
        modificatore_difensori_minimi=int(mod.get("difensori_minimi", 4)),
        modificatore_fasce=fasce,
        switch_massimo=int(dati.get("switch", {}).get("massimo", 0)),
    )
