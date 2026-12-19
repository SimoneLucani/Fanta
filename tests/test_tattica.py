"""Modello tattico delle partite: lettura delle pagine FotMob, stime delle squadre, gol attesi e uso nel programma."""

import math
from pathlib import Path

import pytest

from fanta.config import GiocatoreRosa, leggi_regole
from fanta.fonti.fotmob import StatsStagione
from fanta.fonti.partite import estrai
from fanta.fonti.sosfanta import Partita, Probabili
from fanta.modello import costruisci
from fanta.tattica import (
    GRANDEZZE, PARAMETRI, AnalisiGiornata, Parametri, Stimatore, analizza, caratteristiche, gol_attesi, media_lega,
    numeri, ripartisci,
)

DATI = Path(__file__).parent / "dati"
REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")


def _partita(casa: str, fuori: str, gol: tuple[int, int], xg: tuple[float, float] = (1.2, 1.0), quando: str = "2026-09-01",
             possesso: float = 50.0) -> dict:
    """Un riassunto di partita come quelli salvati da fanta/fonti/partite.py, con numeri semplici."""
    def numeri_squadra(n: int) -> dict:
        return {
            "expected_goals": xg[n], "expected_goals_non_penalty": xg[n], "total_shots": 12.0, "shots_inside_box": 8.0,
            "ShotsOnTarget": 4.0, "big_chance": 2.0, "touches_opp_box": 22.0,
            "BallPossesion": possesso if n == 0 else 100 - possesso, "passes": 450.0, "accurate_passes": 380.0,
            "opposition_half_passes": 200.0, "own_half_passes": 180.0, "accurate_crosses": 4.0,
            "long_balls_accurate": 20.0, "corners": 5.0, "aerials_won": 15.0, "duel_won": 50.0,
            "matchstats.headers.tackles": 15.0, "interceptions": 8.0, "fouls": 12.0, "clearances": 20.0,
            "keeper_saves": 3.0, "red_cards": 0.0, "dribbles_succeeded": 6.0,
        }

    tiri = [dict(squadra=n, xg=xg[n], situazione="RegularPlay", autogol=False) for n in (0, 1)]
    return dict(
        versione=1, id=f"{casa}-{fuori}-{quando}", inizio=quando + "T15:00:00Z", finita=True, xg=True,
        squadre=[dict(nome=casa, gol=gol[0], numeri=numeri_squadra(0)), dict(nome=fuori, gol=gol[1], numeri=numeri_squadra(1))],
        tiri=tiri, giocatori=[],
    )


def _stagione(squadre: list[str], forte: str | None = None) -> list[dict]:
    """Un girone di andata e ritorno; la squadra `forte` segna di più e crea più occasioni."""
    partite = []
    giorno = 0
    for a in squadre:
        for b in squadre:
            if a == b:
                continue
            giorno += 1
            ga = 3 if a == forte else 1
            gb = 3 if b == forte else 1
            xa = 2.2 if a == forte else 1.1
            xb = 2.2 if b == forte else 1.1
            partite.append(_partita(a, b, (ga, gb), (xa, xb), f"2025-{1 + giorno // 28:02d}-{1 + giorno % 28:02d}"))
    return partite


PAR = Parametri(emivita=1000, peso_prior=8, ritorno=1.0, peso_prior_lega=60,
                fattore_neo={"fatti": {"gol": 0.8, "npxg": 0.85}, "subiti": {"gol": 1.2, "npxg": 1.15}},
                intercetta=0.0, coefficienti={"casa": 0.15, "livello": 1.0, "a_npxg": 0.6, "d_npxg": 0.6})


# --- Pagina FotMob ------------------------------------------------------------------------------------------------


def test_estrai_pagina_partita():
    r = estrai((DATI / "partita_fotmob.html").read_text(encoding="utf-8"))
    assert r["finita"] and r["xg"]
    assert [s["nome"] for s in r["squadre"]] == ["Napoli", "Milan"]
    assert [s["gol"] for s in r["squadre"]] == [1, 1]
    numeri_casa = r["squadre"][0]["numeri"]
    assert numeri_casa["expected_goals"] == pytest.approx(1.4)
    assert numeri_casa["BallPossesion"] == 52  # "52" nella pagina
    assert numeri_casa["touches_opp_box"] == 17
    assert len(r["squadre"][0]["titolari"]) == 11
    assert {t["situazione"] for t in r["tiri"]} >= {"RegularPlay", "FastBreak"}
    assert all(t["squadra"] in (0, 1) for t in r["tiri"])
    assert len(r["giocatori"]) == 2 and all(g["minuti"] >= 0 for g in r["giocatori"])


def test_numeri_divisi_per_fase():
    p = _partita("A", "B", (2, 0))
    p["tiri"] = [
        dict(squadra=0, xg=0.3, situazione="RegularPlay", autogol=False),
        dict(squadra=0, xg=0.2, situazione="FastBreak", autogol=False),
        dict(squadra=0, xg=0.1, situazione="FromCorner", autogol=False),
        dict(squadra=0, xg=0.79, situazione="Penalty", autogol=False),
        dict(squadra=1, xg=0.05, situazione="FreeKick", autogol=False),
        dict(squadra=0, xg=0.0, situazione="RegularPlay", autogol=True),
    ]
    del p["squadre"][0]["numeri"]["touches_opp_box"]
    n = numeri(p, 0)
    assert n["xg_azione"] == pytest.approx(0.3)
    assert n["xg_contropiede"] == pytest.approx(0.2)
    assert n["xg_piazzati"] == pytest.approx(0.1)
    assert n["rigori"] == 1
    assert math.isnan(n["tocchi_area"])  # mancante in FotMob: non conta come zero
    assert numeri(p, 1)["xg_piazzati"] == pytest.approx(0.05)


# --- Stime delle squadre ---------------------------------------------------------------------------------------------


def test_stime_partono_dalla_stagione_precedente():
    precedente = _stagione(["A", "B", "C", "D"], forte="A")
    st = Stimatore(precedente, PAR)
    a, b = st.stima("A"), st.stima("B")
    assert a.fatti["npxg"] > b.fatti["npxg"]  # A creava di più
    assert not a.neopromossa
    nuova = st.stima("E")  # non c'era: neopromossa
    assert nuova.neopromossa
    assert nuova.fatti["npxg"] == pytest.approx(st.riferimento["npxg"] * 0.85)
    assert nuova.subiti["gol"] == pytest.approx(st.riferimento["gol"] * 1.2)


def test_stime_seguono_la_stagione_in_corso():
    precedente = _stagione(["A", "B", "C", "D"])
    st = Stimatore(precedente, PAR)
    prima = st.stima("B").fatti["npxg"]
    for i in range(10):
        st.aggiungi(_partita("B", "C", (3, 0), (2.5, 0.5), f"2026-09-{1 + i:02d}"))
    dopo = st.stima("B")
    assert dopo.partite == 10
    assert dopo.fatti["npxg"] > prima * 1.2
    # dieci partite contro le otto "partite" della stagione precedente, rispetto alla media di lega di adesso
    assert st.stima("C").subiti["npxg"] > st.stima("A").subiti["npxg"]


def test_riferimento_segue_il_livello_della_stagione():
    precedente = _stagione(["A", "B", "C", "D"])  # 2 gol a partita
    st = Stimatore(precedente, PAR)
    assert st.livello() == pytest.approx(1.0)
    for i in range(60):
        st.aggiungi(_partita("A", "B", (3, 3), (1.1, 1.1), f"2026-10-{1 + i % 28:02d}"))
    # 120 squadre-partita a 3 gol contro le 60 della stagione precedente a 1 gol
    assert st.livello() == pytest.approx((120 * 3 + 60 * 1) / 180)


# --- Gol attesi -----------------------------------------------------------------------------------------------------


def test_gol_attesi_crescono_con_attacco_e_campo():
    precedente = _stagione(["A", "B", "C", "D"], forte="A")
    st = Stimatore(precedente, PAR)
    rif = st.riferimento
    a, b = st.stima("A", rif), st.stima("B", rif)
    liv = st.livello()
    casa = gol_attesi(PAR, caratteristiche(a, b, 1.0, rif, liv))
    fuori = gol_attesi(PAR, caratteristiche(a, b, 0.0, rif, liv))
    assert casa > fuori
    assert casa == pytest.approx(fuori * math.exp(0.15))
    assert gol_attesi(PAR, caratteristiche(a, b, 1.0, rif, liv)) > gol_attesi(PAR, caratteristiche(b, a, 1.0, rif, liv))
    media = media_lega(rif)
    c = caratteristiche(media, media, 0.5, rif, liv)
    assert c["a_npxg"] == pytest.approx(0.0) and c["d_npxg"] == pytest.approx(0.0)
    assert c["sT_campo"] == pytest.approx(0.0) and c["sT_aerei"] == pytest.approx(0.0)


def test_statistica_assente_vale_come_media():
    # nessun rigore in tutta la lega, tocchi in area mai rilevati: le squadre contano come nella media
    precedente = _stagione(["A", "B", "C", "D"], forte="A")
    for p in precedente:
        for s in p["squadre"]:
            del s["numeri"]["touches_opp_box"]
    st = Stimatore(precedente, PAR)
    rif = st.riferimento
    assert rif["rigori"] == 0 and math.isnan(rif["tocchi_area"])
    c = caratteristiche(st.stima("A", rif), st.stima("B", rif), 1.0, rif, st.livello())
    assert c["a_rigori"] == 0 and c["d_rigori"] == 0 and c["a_tocchi_area"] == 0
    assert all(math.isfinite(v) for v in c.values())
    fasi = ripartisci(st.stima("A", rif), st.stima("B", rif), rif, 1.5)
    assert fasi["rigori"] == 0 and sum(fasi.values()) == pytest.approx(1.5)


def test_ripartisci_somma_i_gol():
    precedente = _stagione(["A", "B", "C", "D"], forte="A")
    st = Stimatore(precedente, PAR)
    rif = st.riferimento
    fasi = ripartisci(st.stima("A", rif), st.stima("B", rif), rif, 2.0)
    assert sum(fasi.values()) == pytest.approx(2.0)
    assert set(fasi) == {"xg_azione", "xg_contropiede", "xg_piazzati", "rigori"}


def test_analizza_giornata():
    squadre = ["A", "B", "C", "D"]
    precedente = _stagione(squadre, forte="A")
    correnti = [_partita("A", "C", (2, 0), (2.0, 0.6), "2026-09-01"), _partita("B", "D", (1, 1), (1.0, 1.0), "2026-09-01")]
    a = analizza([("A", "B"), ("C", "Z")], correnti, precedente, PAR, squadre, "2026/2027")
    assert isinstance(a, AnalisiGiornata)
    assert len(a.partite) == 1 and a.avvisi  # Z non è tra le squadre del campionato
    p = a.partite[0]
    assert p.gol_casa > p.gol_trasferta
    assert sum(p.fasi_casa.values()) == pytest.approx(p.gol_casa)
    assert p.base_casa[0] > p.base_trasferta[0]  # contro una squadra media A segna più di B
    assert 0 < p.possesso_casa < 100
    assert a.classifiche["xg_fatti"]["A"] == 1
    assert a.trova("A", "B") is p and a.trova("B", "A") is None


def test_partita_gia_giocata_non_entra_nella_sua_analisi():
    squadre = ["A", "B", "C", "D"]
    precedente = _stagione(squadre)
    prima = analizza([("A", "B")], [], precedente, PAR, squadre)
    giocata = _partita("A", "B", (5, 0), (4.0, 0.2), "2026-09-01")
    dopo = analizza([("A", "B")], [giocata], precedente, PAR, squadre)
    assert dopo.partite[0].gol_casa == pytest.approx(prima.partite[0].gol_casa)
    assert dopo.partite_stagione == 0
    # per le altre partite conta
    altra = analizza([("A", "C")], [giocata], precedente, PAR, squadre)
    assert altra.partite[0].gol_casa > prima.partite[0].gol_casa


def test_livello_corretto_con_i_gol_veri_della_stagione():
    """Se la stagione segna più di quanto il modello prevedeva, i gol attesi salgono in proporzione (e viceversa)."""
    from dataclasses import replace

    squadre = ["A", "B", "C", "D"]
    precedente = _stagione(squadre)
    tante = [_partita("A", "C", (4, 3), quando="2026-09-01"), _partita("B", "D", (3, 3), quando="2026-09-01"),
             _partita("C", "B", (4, 2), quando="2026-09-08"), _partita("D", "A", (3, 4), quando="2026-09-08")]
    senza = analizza([("A", "B")], tante, precedente, PAR, squadre)
    con = analizza([("A", "B")], tante, precedente, replace(PAR, fiducia_livello=10.0), squadre)
    previsti, veri = con.gol_stagione
    assert veri == 26 and previsti < veri
    assert senza.correzione_livello == 1.0
    assert con.correzione_livello == pytest.approx((veri + 10) / (previsti + 10))
    assert con.partite[0].gol_casa == pytest.approx(senza.partite[0].gol_casa * con.correzione_livello)
    assert con.partite[0].base_trasferta[1] == pytest.approx(senza.partite[0].base_trasferta[1] * con.correzione_livello)
    poche = [_partita("A", "C", (0, 0), quando="2026-09-01"), _partita("B", "D", (0, 0), quando="2026-09-01")]
    assert analizza([("A", "B")], poche, precedente, replace(PAR, fiducia_livello=10.0), squadre).correzione_livello < 1


def test_coefficienti_salvati_validi():
    assert PARAMETRI is not None, "manca fanta/tattica.json (strumenti/tattica.py)"
    precedente = _stagione(["A", "B", "C", "D"], forte="A")
    st = Stimatore(precedente, PARAMETRI)
    rif = st.riferimento
    c = caratteristiche(st.stima("A", rif), st.stima("B", rif), 1.0, rif, st.livello())
    assert set(PARAMETRI.coefficienti) <= set(c)
    assert set(PARAMETRI.fattore_neo["fatti"]) <= set(GRANDEZZE)
    gol = gol_attesi(PARAMETRI, caratteristiche(media_lega(rif), media_lega(rif), 0.5, rif, st.livello()))
    assert 0.6 < gol < 1.6  # due squadre medie: circa la media gol della lega
    assert "2025-2026" in PARAMETRI.verifica
    v = PARAMETRI.verifica["2025-2026"]
    assert v["modello_tattico"]["log_verosimiglianza"] > v["formula_precedente"]["log_verosimiglianza"]
    assert PARAMETRI.fiducia_livello > 0  # correzione del livello con i gol veri della stagione


# --- Uso nel modello della giornata ----------------------------------------------------------------------------------


def test_costruisci_usa_il_modello_tattico():
    squadre = ["A", "B", "C", "D"]
    precedente = _stagione(squadre, forte="A")
    analisi = analizza([("A", "B")], [], precedente, PAR, squadre, "2026/2027")
    probabili = Probabili(partite=[Partita("A", "B", None)])
    rosa = [GiocatoreRosa("Uno", "A", "A"), GiocatoreRosa("Due", "D", "B")]
    senza = costruisci(rosa, probabili, StatsStagione(), REGOLE)
    con = costruisci(rosa, probabili, StatsStagione(), REGOLE, analisi=analisi)
    p = analisi.partite[0]
    assert con.squadre["a"].fonte == "modello tattico" and senza.squadre["a"].fonte == "formula semplice"
    assert con.squadre["a"].gol_attesi == pytest.approx(p.gol_casa)
    assert con.squadre["b"].gol_attesi == pytest.approx(p.gol_trasferta)
    assert con.squadre["a"].gol_fatti_base == pytest.approx(p.base_casa[0])
    # il giocatore di A segna di più contro B in casa che contro una squadra media in campo neutro, in proporzione
    uno = con.giocatori[0]
    assert uno.gol_90 == pytest.approx(uno.gol_90_base * p.gol_casa / p.base_casa[0])


# --- Download ---------------------------------------------------------------------------------------------------------


def _finto_fotmob(monkeypatch, precedenti: int, correnti_date: int, correnti_finite: int):
    import fanta.fonti.partite as partite
    from fanta.fonti.partite import Incontro

    squadre = ["A", "B", "C", "D"]
    stagione_prima = (_stagione(squadre, forte="A") * 30)[:precedenti]
    giocate = [_partita("A", "C", (1, 0), quando=f"2026-09-{1 + i:02d}") for i in range(correnti_date)]
    calendari = {
        "2025/2026": [Incontro(str(i), 1, "A", "B", None, True) for i in range(len(stagione_prima))],
        None: [Incontro(f"n{i}", 1, "A" if i % 2 else "C", "B" if i % 2 else "D", None, i < correnti_finite)
               for i in range(correnti_finite + 4)],
    }
    monkeypatch.setattr(partite, "stagioni", lambda usa_cache=True: ["2026/2027", "2025/2026"])
    monkeypatch.setattr(partite, "calendario", lambda stagione=None, usa_cache=True: calendari[stagione])
    monkeypatch.setattr(partite, "partite_giocate",
                        lambda incontri, *a, **k: stagione_prima if incontri is calendari["2025/2026"] else giocate)


def test_scarica_analisi_senza_stagione_precedente(monkeypatch):
    from fanta.tattica import scarica_analisi

    _finto_fotmob(monkeypatch, precedenti=120, correnti_date=10, correnti_finite=10)
    with pytest.raises(RuntimeError, match="solo 120 partite"):
        scarica_analisi([("A", "B")])


def test_scarica_analisi_avvisa_se_mancano_partite(monkeypatch):
    from fanta.tattica import scarica_analisi

    _finto_fotmob(monkeypatch, precedenti=360, correnti_date=40, correnti_finite=40)
    a = scarica_analisi([("A", "B")])
    assert a is not None and not a.avvisi and a.partite_stagione == 40 and a.stagione == "2026/2027"
    _finto_fotmob(monkeypatch, precedenti=360, correnti_date=30, correnti_finite=40)
    a = scarica_analisi([("A", "B")])
    assert any("10 delle 40 partite" in x for x in a.avvisi)


def test_numeri_giocatori_della_stagione_precedente():
    from fanta.tattica import numeri_giocatori

    partite = [
        {"giocatori": [
            {"id": 1, "minuti": 90.0, "numeri": {"goals": 1.0, "expected_goals": 0.7, "assists": 0.0, "expected_assists": 0.1}},
            {"id": 2, "minuti": 0.0, "numeri": {}},
        ]},
        {"giocatori": [{"id": 1, "minuti": 30.0, "numeri": {"expected_goals": 0.2}}]},
    ]
    n = numeri_giocatori(partite)
    assert set(n) == {1}
    assert n[1] == pytest.approx(dict(minuti=120.0, gol=1.0, xg=0.9, assist=0.0, xa=0.1))
