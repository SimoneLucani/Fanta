"""Taratura della simulazione: contro un avversario medio le medie simulate devono tornare a quelle di partenza."""

from pathlib import Path

import numpy as np
import pytest

from fanta.config import GiocatoreRosa, leggi_regole
from fanta.fonti.sosfanta import Partita
from fanta.modello import ModelloGiornata, ParametriGiocatore, ParametriSquadra
from fanta.simulazione import simula

REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")
N = 200_000


def _modello(ruolo: str, gol_attesi_a: float = 1.4, gol_attesi_b: float = 1.4) -> ModelloGiornata:
    partita = Partita("A", "B", None)
    giocatore = ParametriGiocatore(
        rosa=GiocatoreRosa("X", ruolo, "A"),
        partita=partita,
        squadra_sos="A",
        in_casa=True,
        p_titolare=1.0,
        p_subentra=0.0,
        gol_90=0.3 * gol_attesi_a / 1.4,
        assist_90=0.1 * gol_attesi_a / 1.4,
        gol_90_base=0.3,
        assist_90_base=0.1,
        gialli_90=0.2,
        rossi_90=0.01,
        autogol_90=0.0,
        voto_medio=6.3,
        minuti_da_titolare=90,
    )
    squadre = {
        "a": ParametriSquadra("A", gol_attesi_a, 1.4, 1.4),
        "b": ParametriSquadra("B", gol_attesi_b, 1.4, 1.4),
    }
    return ModelloGiornata([giocatore], squadre, [], [])


def test_partita_media_rispetta_le_medie():
    mondo = simula(_modello("A"), REGOLE, n=N, seme=1)
    gioca = mondo.ha_voto[0]
    assert mondo.voto[0][gioca].mean() == pytest.approx(6.3, abs=0.02)
    bonus_atteso = 3 * 0.3 + 1 * 0.1 - 0.5 * 0.2 - 1 * 0.01
    bonus = mondo.fantavoto[0][gioca].mean() - mondo.voto[0][gioca].mean()
    assert bonus == pytest.approx(bonus_atteso, abs=0.03)


def test_partita_facile_alza_voto_e_bonus():
    media = simula(_modello("A"), REGOLE, n=N, seme=1)
    facile = simula(_modello("A", gol_attesi_a=2.2, gol_attesi_b=0.8), REGOLE, n=N, seme=1)
    assert facile.voto[0].mean() > media.voto[0].mean() + 0.1
    assert facile.fantavoto[0].mean() > media.fantavoto[0].mean() + 0.5


def test_portiere_partita_facile():
    media = simula(_modello("P"), REGOLE, n=N, seme=1)
    facile = simula(_modello("P", gol_attesi_b=0.7), REGOLE, n=N, seme=1)
    gioca = media.ha_voto[0]
    assert media.voto[0][gioca].mean() == pytest.approx(6.3, abs=0.02)
    assert facile.porta_inviolata[0][facile.ha_voto[0]].mean() == pytest.approx(np.exp(-0.7), abs=0.01)
    assert facile.fantavoto[0].mean() > media.fantavoto[0].mean() + 0.8


def test_gol_del_giocatore_legati_a_quelli_della_squadra():
    modello = _modello("A")
    modello.giocatori[0].gol_90 = 0.6
    mondo = simula(modello, REGOLE, n=50_000, seme=2)
    # In media i gol restano quelli attesi...
    assert mondo.gol[0].mean() == pytest.approx(0.6, abs=0.02)
    # ...e quando segna lui la squadra ha segnato: il voto sale per il gol e per il risultato.
    segnato = mondo.gol[0] > 0
    assert mondo.voto[0][segnato].mean() > mondo.voto[0][~segnato].mean() + 0.8


def test_subentrato_tarato_sui_voti_veri():
    from fanta.modello import MINUTI_DA_SUBENTRATO
    from fanta.taratura import TARATURA

    modello = _modello("A")
    g = modello.giocatori[0]
    g.p_titolare, g.p_subentra = 0.0, 1.0
    mondo = simula(modello, REGOLE, n=N, seme=3)
    gioca = mondo.ha_voto[0]
    assert gioca.all() and not mondo.titolare[0].any()
    # Gol e assist: i minuti da subentrato al ritmo da titolare, per i fattori misurati sui subentrati a voto.
    minuti = MINUTI_DA_SUBENTRATO / 90
    assert mondo.gol[0].mean() == pytest.approx(0.3 * minuti * TARATURA.fattori_subentrato["gol"], rel=0.05)
    assert mondo.assist[0].mean() == pytest.approx(0.1 * minuti * TARATURA.fattori_subentrato["assist"], rel=0.05)
    # Senza eventi personali il voto è quello dei subentrati, qualunque sia la media del giocatore.
    senza = gioca & (mondo.gol[0] == 0) & (mondo.assist[0] == 0) & (mondo.fantavoto[0] == mondo.voto[0])
    assert mondo.voto[0][senza].mean() == pytest.approx(TARATURA.voto_subentrato, abs=0.03)


def test_taratura_senza_titolari_e_subentrati(tmp_path):
    import json

    from fanta.taratura import FILE, carica

    d = json.loads(FILE.read_text(encoding="utf-8"))
    assert 0.001 < d["in_campo"]["titolari_senza_voto"] < 0.01
    del d["in_campo"]
    vecchio = tmp_path / "taratura.json"
    vecchio.write_text(json.dumps(d), encoding="utf-8")
    t = carica(vecchio)  # senza la sezione restano i valori di prima
    assert t.titolari_senza_voto == 0.02 and t.voto_subentrato == 6.0
    assert t.fattori_subentrato == {"gol": 1.0, "assist": 1.0, "cartellini": 1.0}
