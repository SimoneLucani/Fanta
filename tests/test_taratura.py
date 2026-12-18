"""Numeri ricavati dai voti delle stagioni passate (fanta/taratura.json): ci sono tutti e hanno valori sensati."""

import pytest

from fanta.config import GiocatoreRosa
from fanta.fonti.fotmob import StatGiocatore, StatsStagione
from fanta.modello import MEDIA_VOTO_RUOLO, PESO_RATING, SCARTO_RATING, ParametriGiocatore, _applica_stats
from fanta.nomi import chiave_squadra
from fanta.taratura import EFFETTI, RUOLI, TARATURA, carica


def test_file_completo():
    t = carica()
    for r in RUOLI:
        assert set(t.effetti[r]) == set(EFFETTI)
        assert 5.7 < t.media_voto[r] < 6.4
        assert 0.2 < t.deviazione_voto[r] < 0.6
        assert 0 <= t.peso_rating[r] <= 0.6
        assert abs(t.scarto_rating[r]) < 0.3
    assert t.voti > 10_000 and len(t.stagioni) >= 2
    assert "voti ufficiali" in t.descrizione


def test_effetti_con_il_segno_giusto():
    e = TARATURA.effetti
    for r in "DCA":
        assert 0.6 < e[r]["primo_gol"] < 1.5
        assert e[r]["assist"] > 0.2
    for r in RUOLI:
        assert e[r]["espulsione"] < -0.5
        assert e[r]["vittoria"] >= 0 >= e[r]["sconfitta"]
        assert e[r]["porta_inviolata"] > 0 > e[r]["gol_subiti_oltre_primo"]
    assert e["P"]["rigore_parato"] > 0.4
    assert e["P"]["primo_gol"] == 0  # i portieri non segnano: effetto non stimato, vale 0
    # Ogni gol subito pesa sul voto del portiere più che su quello di un attaccante.
    assert e["P"]["gol_subiti_oltre_primo"] < e["A"]["gol_subiti_oltre_primo"]


def test_partita_tipo():
    assert 0.1 < TARATURA.rigori_a_partita < 0.25
    assert 0.1 < TARATURA.rigori_parati < 0.3
    assert 0.5 < TARATURA.assist_per_gol < 0.8
    assert TARATURA.fattore_trasferta < 1 < TARATURA.fattore_casa


def _voto_di_partenza(ruolo: str, rating: float, presenze: int = 1000) -> float:
    stats = StatsStagione([StatGiocatore("Mario Rossi", "Inter", minuti=90.0 * presenze, presenze=presenze, rating=rating)])
    par = ParametriGiocatore(rosa=GiocatoreRosa("Rossi", ruolo, "Inter"))
    _applica_stats(par, stats, chiave_squadra("Inter"), 6.9)
    return par.voto_medio


@pytest.mark.parametrize("ruolo", list(RUOLI))
def test_rating_medio_del_ruolo_da_la_media_del_ruolo(ruolo):
    # Il rating si confronta con la media del suo ruolo: un portiere nella media dei portieri non è "sotto la media".
    assert _voto_di_partenza(ruolo, 6.9 + SCARTO_RATING[ruolo]) == pytest.approx(MEDIA_VOTO_RUOLO[ruolo])


@pytest.mark.parametrize("ruolo", list(RUOLI))
def test_rating_alto_alza_il_voto_di_partenza(ruolo):
    voto = _voto_di_partenza(ruolo, 6.9 + SCARTO_RATING[ruolo] + 0.5)
    assert voto == pytest.approx(min(6.6, MEDIA_VOTO_RUOLO[ruolo] + PESO_RATING[ruolo] * 0.5), abs=0.01)


def test_bonus_tarato():
    t = TARATURA
    assert 0.25 < t.media_gol_90["A"] < 0.45 and t.media_gol_90["D"] < t.media_gol_90["C"] < t.media_gol_90["A"]
    assert 0.03 < t.media_assist_90["D"] < t.media_assist_90["A"] < 0.2
    assert 0.5 <= t.peso_xg <= 1 and 0.5 <= t.peso_xa <= 1
    assert t.peso_stagione_precedente > 0 and t.partite_peso_bonus > 12


def _tassi(precedente=None, minuti=360.0):
    stats = StatsStagione([StatGiocatore("Mario Rossi", "Inter", id=7, minuti=minuti, presenze=4, xg=0.4, gol=0.0,
                                         xa=0.2, assist=0.0)])
    par = ParametriGiocatore(rosa=GiocatoreRosa("Rossi", "A", "Inter"))
    _applica_stats(par, stats, chiave_squadra("Inter"), 6.9, precedente)
    return par


def test_stagione_precedente_nei_gol_attesi():
    # Con pochi minuti quest'anno, i numeri della stagione precedente spostano la stima più della media di ruolo.
    senza = _tassi()
    buona = _tassi({7: dict(minuti=2700.0, gol=18.0, xg=16.0, assist=4.0, xa=5.0)})
    scarsa = _tassi({7: dict(minuti=2700.0, gol=1.0, xg=2.0, assist=0.0, xa=1.0)})
    assert scarsa.gol_90 < senza.gol_90 < buona.gol_90
    assert buona.gol_90 > 0.4 and buona.minuti_stagione_precedente == 2700.0
    assert scarsa.assist_90 < senza.assist_90 < buona.assist_90
    # Un altro giocatore (altro id) non conta.
    assert _tassi({8: dict(minuti=2700.0, gol=18.0, xg=16.0, assist=4.0, xa=5.0)}).gol_90 == senza.gol_90
