import math

import numpy as np
import pytest

from fanta.fonti.quote import _poisson, gol_attesi, leggi_giocatori, leggi_partite, senza_margine


def _probabilita(lc: float, lt: float, linea: float = 2.5) -> tuple[float, float, float, float]:
    pc, pt = _poisson(np.array(lc)), _poisson(np.array(lt))
    r = np.outer(pc, pt)
    n = r.shape[0]
    diff = np.subtract.outer(np.arange(n), np.arange(n))
    somma = np.add.outer(np.arange(n), np.arange(n))
    return r[diff > 0].sum(), r[diff == 0].sum(), r[diff < 0].sum(), r[somma > linea].sum()


def test_senza_margine():
    p = senza_margine([1.9, 1.9])
    assert p == pytest.approx([0.5, 0.5])
    p = senza_margine([2.0, 3.4, 3.8])
    assert sum(p) == pytest.approx(1)
    assert p[0] > p[1] > p[2]


@pytest.mark.parametrize("lc,lt", [(1.85, 0.95), (1.2, 1.2), (0.8, 2.3)])
def test_gol_attesi_ritrova_le_medie(lc, lt):
    gc, gt = gol_attesi(*_probabilita(lc, lt), linea=2.5)
    assert gc == pytest.approx(lc, abs=0.01)
    assert gt == pytest.approx(lt, abs=0.01)


def _evento():
    pc, px, pt, po = _probabilita(1.6, 1.0)
    margine = 1.05
    return {
        "id": "abc",
        "home_team": "Atalanta BC",
        "away_team": "Genoa",
        "commence_time": "2026-12-13T14:00:00Z",
        "bookmakers": [
            {
                "key": "libro",
                "markets": [
                    {
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Atalanta BC", "price": 1 / (pc * margine)},
                            {"name": "Genoa", "price": 1 / (pt * margine)},
                            {"name": "Draw", "price": 1 / (px * margine)},
                        ],
                    },
                    {
                        "key": "totals",
                        "outcomes": [
                            {"name": "Over", "price": 1 / (po * margine), "point": 2.5},
                            {"name": "Under", "price": 1 / ((1 - po) * margine), "point": 2.5},
                            {"name": "Over", "price": 3.5, "point": 3.5},
                        ],
                    },
                ],
            }
        ],
    }


def test_leggi_partite():
    (q,) = leggi_partite([_evento()])
    assert (q.casa, q.trasferta) == ("Atalanta BC", "Genoa")
    assert q.inizio.isoformat() == "2026-12-13T14:00:00+00:00"
    assert q.p_casa + q.p_pareggio + q.p_trasferta == pytest.approx(1)
    assert q.linea == 2.5
    assert q.gol_casa == pytest.approx(1.6, abs=0.02)
    assert q.gol_trasferta == pytest.approx(1.0, abs=0.02)


def test_leggi_giocatori():
    evento = {
        "bookmakers": [
            {
                "markets": [
                    {
                        "key": "player_goal_scorer_anytime",
                        "outcomes": [
                            {"name": "Yes", "description": "Mario Rossi", "price": 4.0},
                            {"name": "No", "description": "Mario Rossi", "price": 1.2},
                        ],
                    },
                    {
                        "key": "player_assists",
                        "outcomes": [
                            {"name": "Over", "description": "Mario Rossi", "price": 5.0, "point": 0.5},
                            {"name": "Over", "description": "Mario Rossi", "price": 20.0, "point": 1.5},
                        ],
                    },
                ]
            },
            {
                "markets": [
                    {
                        "key": "player_goal_scorer_anytime",
                        "outcomes": [
                            {"name": "Yes", "description": "Mario Rossi", "price": 5.0},
                            {"name": "Yes", "description": "Luca Bianchi", "price": 10.0},
                        ],
                    }
                ]
            },
        ]
    }
    g = {q.nome: q for q in leggi_giocatori(evento)}
    assert g["Mario Rossi"].p_gol == pytest.approx((0.25 + 0.2) / 2)
    assert g["Mario Rossi"].p_assist == pytest.approx(0.2)
    assert g["Luca Bianchi"].p_gol == pytest.approx(0.1)
    assert g["Luca Bianchi"].p_assist is None
    assert not math.isnan(g["Mario Rossi"].p_gol)


def test_chiave_mancante(tmp_path, monkeypatch):
    from fanta.fonti.quote import verifica_chiave

    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    assert verifica_chiave(tmp_path) == ("manca", None)


def test_quote_al_blocco_restano_quelle_dell_ultimo_giro(tmp_path):
    import json
    from datetime import datetime, timezone

    from fanta.fonti.quote import QuoteGiocatore, QuotePartita, registra_al_blocco

    file = tmp_path / "quote_al_blocco.json"
    inizio = datetime(2026, 12, 18, 17, 30, tzinfo=timezone.utc)

    def partita(p_gol):
        return QuotePartita("x", "Frosinone", "Lazio", inizio, p_casa=0.3, p_pareggio=0.3, p_trasferta=0.4,
                            gol_casa=1.1, gol_trasferta=1.4, giocatori=[QuoteGiocatore("Fares Ghedjemis", p_gol, 0.12)])

    registra_al_blocco("16", [partita(0.25)], datetime(2026, 12, 11, tzinfo=timezone.utc), file)
    registra_al_blocco("17", [partita(0.20)], datetime(2026, 12, 17, tzinfo=timezone.utc), file)
    registra_al_blocco("17", [partita(0.22)], datetime(2026, 12, 18, 16, 45, tzinfo=timezone.utc), file)
    dati = json.loads(file.read_text(encoding="utf-8"))
    assert set(dati) == {"16", "17"}
    assert dati["17"]["salvate"].startswith("2026-12-18T16:45")
    p = dati["17"]["partite"][0]
    assert (p["casa"], p["trasferta"], p["gol_trasferta"]) == ("Frosinone", "Lazio", 1.4)
    assert p["giocatori"] == [["Fares Ghedjemis", 0.22, 0.12]]
    assert dati["16"]["partite"][0]["giocatori"][0][1] == 0.25
