from pathlib import Path

import pytest

from fanta.config import GiocatoreRosa, data_export, leggi_regole, leggi_rosa
from fanta.modello import PARTITE_PESO_BONUS, ParametriGiocatore, _applica_leghe

DATI = Path(__file__).parent / "dati"
REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")


def test_legge_export_leghe():
    rosa = leggi_rosa(DATI / "rosa_leghe.csv")
    assert [(g.ruolo, g.nome, g.squadra) for g in rosa] == [
        ("P", "Butez", "Como"),
        ("D", "Dimarco", "Inter"),
        ("C", "Barella", "Inter"),
        ("A", "Ghedjemis", "Frosinone"),
        ("A", "Nuovo", "Frosinone"),
    ]
    ghedjemis = rosa[3]
    assert (ghedjemis.media_voto, ghedjemis.fanta_media, ghedjemis.partite_a_voto) == (6.62, 7.46, 12)
    assert rosa[4].media_voto is None


def test_data_export_dal_nome_del_file():
    assert data_export(Path("squadra_rosa_2026-12-11.csv")).isoformat() == "2026-12-11"
    assert data_export(Path("rosa.csv")) is None


def _parametri(**kw) -> ParametriGiocatore:
    g = GiocatoreRosa("X", kw.pop("ruolo", "A"), "Squadra", **kw)
    return ParametriGiocatore(rosa=g, gol_90=0.4, assist_90=0.1, gialli_90=0.1, rossi_90=0.0, minuti_da_titolare=90)


def test_voto_e_bonus_da_leghe():
    par = _parametri(media_voto=6.6, fanta_media=7.6, partite_a_voto=10000)  # tante partite: niente restringimento
    _applica_leghe(par, REGOLE)
    assert par.fonte_medie == "Leghe"
    assert par.voto_medio == pytest.approx(6.6, abs=0.01)
    # Bonus medio a partita = 3 gol/90 + 1 assist/90 - 0,5 gialli/90 = Fanta Media - Media Voto = 1.0
    bonus = 3 * par.gol_90 + 1 * par.assist_90 - 0.5 * par.gialli_90
    assert bonus == pytest.approx(1.0, abs=0.01)


def test_senza_dati_leghe_non_cambia_niente():
    par = _parametri(media_voto=None, fanta_media=None, partite_a_voto=0)
    _applica_leghe(par, REGOLE)
    assert par.fonte_medie == "media di ruolo"
    assert (par.gol_90, par.assist_90) == (0.4, 0.1)


def test_portiere_solo_voto():
    par = _parametri(ruolo="P", media_voto=6.4, fanta_media=5.0, partite_a_voto=1000)
    _applica_leghe(par, REGOLE)
    assert par.voto_medio == pytest.approx(6.4, abs=0.01)
    assert (par.gol_90, par.assist_90) == (0.4, 0.1)


def test_bonus_tra_leghe_e_occasioni():
    # Il bonus di Leghe (1,0) pesa n / (n + PARTITE_PESO_BONUS), quello dalle occasioni il resto.
    par = _parametri(media_voto=6.0, fanta_media=7.0, partite_a_voto=12)
    occasioni = 3 * par.gol_90 + 1 * par.assist_90 - 0.5 * par.gialli_90  # 1.25 - 0.05 = 1.2
    _applica_leghe(par, REGOLE)
    bonus = 3 * par.gol_90 + 1 * par.assist_90 - 0.5 * par.gialli_90
    atteso = (1.0 * 12 + occasioni * PARTITE_PESO_BONUS) / (12 + PARTITE_PESO_BONUS)
    assert bonus == pytest.approx(atteso, abs=0.01)
    assert PARTITE_PESO_BONUS > 12  # tarato: la Fanta Media, che conta i gol già fatti, aggiunge poco alle occasioni


def test_media_voto_avvicinata_al_voto_di_partenza():
    par = _parametri(media_voto=6.6, fanta_media=6.6, partite_a_voto=12)
    par.voto_medio = 6.0  # voto di partenza (ruolo e rating)
    _applica_leghe(par, REGOLE)
    assert par.voto_medio == pytest.approx(6.24)  # con 12 partite la Media Voto di Leghe pesa il 40%
