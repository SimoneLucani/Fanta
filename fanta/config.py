"""Lettura della rosa (export CSV di Leghe Fantacalcio o rosa.json) e delle regole della lega (lega.json)."""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

RUOLI = ("P", "D", "C", "A")


@dataclass
class GiocatoreRosa:
    nome: str
    ruolo: str  # P, D, C, A
    squadra: str
    nome_sosfanta: str | None = None  # facoltativi: servono solo se l'abbinamento automatico sbaglia
    nome_fotmob: str | None = None
    # Dall'export di Leghe Fantacalcio, se disponibile.
    media_voto: float | None = None
    fanta_media: float | None = None
    partite_a_voto: int | None = None


@dataclass
class Regole:
    moduli: list[tuple[int, int, int]]  # (difensori, centrocampisti, attaccanti)
    bonus_gol: dict[str, float]
    bonus_assist: float
    malus_ammonizione: float
    malus_espulsione: float
    malus_gol_subito: float
    bonus_porta_inviolata: float
    bonus_rigore_parato: float
    malus_autogol: float
    modificatore_attivo: bool
    modificatore_difensori_minimi: int
    modificatore_fasce: list[tuple[float, float]]  # (media minima, punti), dalla più alta
    switch_massimo: int
    soglia_primo_gol: float = 66  # punti per il primo gol al fantacalcio
    punti_per_gol: float = 6  # poi un gol ogni tanti punti
    malus_rigore_sbagliato: float = -3  # conta solo nel resoconto con i voti veri: la simulazione non ha i rigori sbagliati

    def gol_fanta(self, punti):
        """Gol al fantacalcio corrispondenti ai punti (funziona anche su array numpy)."""
        import numpy as np

        return np.maximum(0, np.floor((np.asarray(punti) - self.soglia_primo_gol) / self.punti_per_gol) + 1)


def _numero(testo: str | None) -> float | None:
    testo = (testo or "").strip().replace(",", ".")
    try:
        return float(testo)
    except ValueError:
        return None


def leggi_rosa_csv(percorso: Path) -> list[GiocatoreRosa]:
    """Legge l'export della rosa di Leghe Fantacalcio (CSV separato da punto e virgola)."""
    grezzo = Path(percorso).read_bytes()
    try:
        testo = grezzo.decode("utf-8-sig")
    except UnicodeDecodeError:
        testo = grezzo.decode("latin-1")
    righe = csv.DictReader(io.StringIO(testo), delimiter=";")
    mancanti = {"Ruolo", "Nome", "Squadra"} - set(righe.fieldnames or [])
    if mancanti:
        raise ValueError(f"In {percorso} mancano le colonne {sorted(mancanti)}: è l'export della rosa di Leghe?")
    rosa = []
    for r in righe:
        ruolo = (r.get("Ruolo") or "").strip().upper()
        if ruolo not in RUOLI:
            continue
        partite = _numero(r.get("Partite Giocate (a voto)"))
        rosa.append(
            GiocatoreRosa(
                nome=r["Nome"].strip(),
                ruolo=ruolo,
                squadra=r["Squadra"].strip(),
                media_voto=_numero(r.get("Media Voto")),
                fanta_media=_numero(r.get("Fanta Media")),
                partite_a_voto=int(partite) if partite is not None else None,
            )
        )
    return rosa


def data_export(percorso: Path) -> date | None:
    """Data dell'export, letta dal nome del file (es. ..._rosa_2026-12-11.csv)."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", Path(percorso).name)
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def trova_rosa(cartella: Path) -> Path | None:
    """L'export CSV più recente nella cartella rosa/, altrimenti rosa.json."""
    esportati = list((cartella / "rosa").glob("*.csv"))
    if esportati:
        return max(esportati, key=lambda p: (data_export(p) or date.min, p.stat().st_mtime))
    json_ = cartella / "rosa.json"
    return json_ if json_.exists() else None


def leggi_rosa(percorso: Path) -> list[GiocatoreRosa]:
    if Path(percorso).suffix.lower() == ".csv":
        return leggi_rosa_csv(percorso)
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
        bonus_rigore_parato=float(b.get("rigore_parato", 0)),
        malus_autogol=float(b.get("autogol", 0)),
        modificatore_attivo=bool(mod.get("attivo", False)),
        modificatore_difensori_minimi=int(mod.get("difensori_minimi", 4)),
        modificatore_fasce=fasce,
        switch_massimo=int(dati.get("switch", {}).get("massimo", 0)),
        soglia_primo_gol=float(dati.get("soglie_gol", {}).get("primo_gol", 66)),
        punti_per_gol=float(dati.get("soglie_gol", {}).get("ogni", 6)),
        malus_rigore_sbagliato=float(b.get("rigore_sbagliato", -3)),
    )
