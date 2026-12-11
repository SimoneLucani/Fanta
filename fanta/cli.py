"""Comando da terminale: python -m fanta"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from fanta.config import RUOLI, leggi_regole, leggi_rosa
from fanta.fonti.fotmob import scarica_stats
from fanta.fonti.sosfanta import Partita, scarica_probabili
from fanta.modello import ModelloGiornata, costruisci
from fanta.ottimizzatore import Ottimizzatore, Risultato
from fanta.rete import ErroreRete
from fanta.simulazione import Mondo, simula

CARTELLA = Path(__file__).resolve().parent.parent

try:
    from zoneinfo import ZoneInfo

    FUSO = ZoneInfo("Europe/Rome")
except Exception:  # su Windows senza il pacchetto tzdata
    FUSO = timezone(timedelta(hours=1))


GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]


def _ora(d: datetime | None) -> str:
    if not d:
        return ""
    d = d.astimezone(FUSO)
    return f"{GIORNI[d.weekday()]} {d:%d/%m %H:%M}"


def _partita(p: Partita | None, squadra: str | None) -> str:
    if not p or not squadra:
        return "non gioca"
    if p.in_casa(squadra):
        return f"vs {p.trasferta} (casa)"
    return f"vs {p.casa} (fuori)"


def _tabella(righe: list[list[str]], allinea_destra: set[int]) -> str:
    larghezze = [max(len(r[c]) for r in righe) for c in range(len(righe[0]))]
    out = []
    for j, r in enumerate(righe):
        celle = [x.rjust(w) if c in allinea_destra else x.ljust(w) for c, (x, w) in enumerate(zip(r, larghezze))]
        out.append("  " + "  ".join(celle).rstrip())
        if j == 0:
            out.append("  " + "  ".join("-" * w for w in larghezze))
    return "\n".join(out)


def stampa(risultato: Risultato, modello: ModelloGiornata, mondo: Mondo, partite: list[Partita], dettagli: bool) -> None:
    f, esito = risultato.formazione, risultato.esito
    g = modello.giocatori
    valore = mondo.fantavoto.mean(axis=1)
    presenze = mondo.ha_voto.sum(axis=1)
    se_gioca = np.where(presenze > 0, mondo.fantavoto.sum(axis=1) / np.maximum(presenze, 1), 0.0)

    inizi = [p.inizio for p in partite if p.inizio]
    periodo = f" ({_ora(min(inizi))} → {_ora(max(inizi))})" if inizi else ""
    print(f"\nFORMAZIONE CONSIGLIATA{periodo}\n")
    basso, alto = np.percentile(esito.totale, [10, 90])
    print(f"  Modulo {'-'.join(map(str, f.modulo))}")
    print(f"  Punteggio atteso: {esito.totale.mean():.1f}  (8 volte su 10 tra {basso:.0f} e {alto:.0f})")
    if esito.modificatore.any():
        print(
            f"  Modificatore difesa: +{esito.modificatore.mean():.2f} in media "
            f"(scatta nel {100 * (esito.modificatore > 0).mean():.0f}% dei casi)"
        )
    manca = (esito.in_campo < 11).mean()
    if manca > 0.005:
        print(f"  Rischio di giocare in meno di 11: {100 * manca:.0f}%")

    print("\nTITOLARI")
    righe = [["Ruolo", "Giocatore", "Squadra", "Partita", "Titolare", "FV se gioca", "FV atteso"]]
    for r in RUOLI:
        for i in sorted(f.titolari[r], key=lambda i: -valore[i]):
            righe.append([
                r, g[i].rosa.nome, g[i].rosa.squadra, _partita(g[i].partita, g[i].squadra_sos),
                f"{100 * g[i].p_titolare:.0f}%", f"{se_gioca[i]:.1f}", f"{valore[i]:.1f}",
            ])
    print(_tabella(righe, {4, 5, 6}))

    if f.switch:
        print("\nSWITCH")
        for s, b in f.switch.items():
            print(f"  {g[s].rosa.nome} ⇄ {g[b].rosa.nome}: se {g[s].rosa.nome} non parte titolare, gioca {g[b].rosa.nome}")

    print("\nPANCHINA (in ordine di ingresso, ruolo per ruolo)")
    for r in RUOLI:
        nomi = [f"{g[i].rosa.nome} ({100 * mondo.ha_voto[i].mean():.0f}%)" for i in f.panchina[r]]
        print(f"  {r}: " + (", ".join(nomi) if nomi else "-"))
    print("  (tra parentesi la probabilità che prenda voto)")

    altri = sorted(risultato.medie_per_modulo.items(), key=lambda x: -x[1])
    print("\nALTRI MODULI: " + " · ".join(f"{m} {v:.1f}" for m, v in altri))

    if dettagli:
        print("\nTUTTA LA ROSA")
        righe = [["Ruolo", "Giocatore", "Squadra", "SOS Fanta", "FotMob", "Titolare", "Prende voto", "Gol/90", "FV se gioca", "FV atteso"]]
        for i, x in sorted(enumerate(g), key=lambda t: (RUOLI.index(t[1].rosa.ruolo), -valore[t[0]])):
            righe.append([
                x.rosa.ruolo, x.rosa.nome, x.rosa.squadra, x.nome_sos or "?", x.nome_fotmob or "?",
                f"{100 * x.p_titolare:.0f}%", f"{100 * mondo.ha_voto[i].mean():.0f}%", f"{x.gol_90:.2f}",
                f"{se_gioca[i]:.1f}", f"{valore[i]:.1f}",
            ])
        print(_tabella(righe, {5, 6, 7, 8, 9}))

    avvisi = modello.avvisi + [a for x in g for a in x.avvisi]
    if avvisi:
        print("\nAVVISI")
        for a in avvisi:
            print(f"  - {a}")
    print()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fanta", description="Consiglia la formazione per la prossima giornata.")
    parser.add_argument("--rosa", type=Path, default=CARTELLA / "rosa.json", help="file della rosa (default: rosa.json)")
    parser.add_argument("--lega", type=Path, default=CARTELLA / "lega.json", help="file delle regole (default: lega.json)")
    parser.add_argument("--simulazioni", type=int, default=10000, help="quante giornate simulare (default: 10000)")
    parser.add_argument("--aggiorna", action="store_true", help="riscarica tutti i dati ignorando la cache")
    parser.add_argument("--dettagli", action="store_true", help="mostra anche la tabella di tutta la rosa")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if not args.rosa.exists():
        print(f"Non trovo la rosa in {args.rosa}. Copia rosa.esempio.json in rosa.json e inserisci i tuoi giocatori.")
        return 1
    try:
        rosa = leggi_rosa(args.rosa)
        regole = leggi_regole(args.lega)
    except (ValueError, KeyError) as e:
        print(f"Errore nei file di configurazione: {e}")
        return 1

    print("Scarico le probabili formazioni da SOS Fanta...")
    try:
        probabili = scarica_probabili(usa_cache=not args.aggiorna)
        print("Scarico le statistiche della stagione da FotMob...")
        stats = scarica_stats(usa_cache=not args.aggiorna)
    except (ErroreRete, RuntimeError) as e:
        print(f"Errore: {e}")
        return 1

    modello = costruisci(rosa, probabili, stats)
    print(f"Simulo {args.simulazioni} giornate e cerco la formazione migliore...")
    mondo = simula(modello, regole, n=args.simulazioni)
    risultato = Ottimizzatore(mondo, modello, regole).migliore()
    stampa(risultato, modello, mondo, probabili.partite, args.dettagli)
    return 0
