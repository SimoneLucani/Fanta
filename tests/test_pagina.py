"""Rapporto e pagina web: si costruiscono da una giornata simulata piccola, senza scaricare niente."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from fanta.cli import quote_da_scaricare
from fanta.config import GiocatoreRosa, leggi_regole
from fanta.fonti.sosfanta import Partita
from fanta.modello import ModelloGiornata, ParametriGiocatore, ParametriSquadra
from fanta.ottimizzatore import Ottimizzatore
from fanta.pagina import scrivi
from fanta.rapporto import crea
from fanta.simulazione import simula

REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")
INIZIO = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)


def _giornata():
    partita = Partita("Casa", "Fuori", INIZIO)
    ruoli = ["P", "P"] + ["D"] * 6 + ["C"] * 6 + ["A"] * 4
    giocatori = []
    for i, r in enumerate(ruoli):
        nome = "<b>Strano</b>" if i == 3 else f"G{i}"
        giocatori.append(
            ParametriGiocatore(
                rosa=GiocatoreRosa(nome, r, "Casa", media_voto=6.0, fanta_media=6.5, partite_a_voto=10),
                partita=partita, squadra_sos="Casa", in_casa=True, stato_sos="titolare",
                p_titolare=0.9 if i % 3 else 0.6, p_subentra=0.2,
                gol_90=0.05 * i / 10, assist_90=0.05, gialli_90=0.2, voto_medio=6.0 + 0.02 * i, minuti_da_titolare=85,
            )
        )
    squadre = {"casa": ParametriSquadra("Casa", 1.5, 1.4, 1.2), "fuori": ParametriSquadra("Fuori", 1.1, 1.3, 1.4)}
    modello = ModelloGiornata(giocatori, squadre, [], ["avviso di prova"])
    mondo = simula(modello, REGOLE, n=2000)
    ott = Ottimizzatore(mondo, modello, REGOLE)
    risultato = ott.migliore()
    return crea(
        risultato, modello, mondo, [partita], REGOLE, ott.alternative(risultato.formazione),
        adesso=INIZIO - timedelta(days=1), info=["info di prova"],
    )


def test_rapporto():
    r = _giornata()
    assert sum(len(v) for v in r.titolari.values()) == 11
    assert abs(sum(r.distribuzione_gol_fanta) - 1) < 1e-9
    assert not r.giornata_iniziata
    assert r.inizio_giornata.startswith("sab 12/12")
    assert "avviso di prova" in r.avvisi


def test_pagina(tmp_path):
    r = _giornata()
    scrivi(r, tmp_path, repo="utente/fanta")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Formazione consigliata" in html
    assert "&lt;b&gt;Strano&lt;/b&gt;" in html and "<b>Strano</b>" not in html  # i nomi sono sempre protetti
    assert "utente/fanta/actions" in html
    for f in ("rapporto.json", "manifest.webmanifest", "sw.js", "icona-192.png"):
        assert (tmp_path / f).exists()


def test_gol_al_fantacalcio():
    assert list(REGOLE.gol_fanta(np.array([60, 65.5, 66, 71.5, 72, 90]))) == [0, 0, 1, 1, 2, 5]


def test_quote_solo_quando_servono():
    partite = [Partita("A", "B", INIZIO), Partita("C", "D", INIZIO + timedelta(days=2))]
    assert quote_da_scaricare(partite, INIZIO - timedelta(days=1), 2.5) == (True, None)
    assert not quote_da_scaricare(partite, INIZIO - timedelta(days=5), 2.5)[0]  # troppo presto
    assert not quote_da_scaricare(partite, INIZIO + timedelta(hours=1), 2.5)[0]  # giornata iniziata
