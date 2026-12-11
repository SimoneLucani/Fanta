from pathlib import Path

from fanta.fonti.sosfanta import DUBBIO, INDISPONIBILE, PANCHINA, TITOLARE, leggi_probabili

HTML = (Path(__file__).parent / "dati" / "probabili_una_partita.html").read_text(encoding="utf-8")


def test_partita():
    p = leggi_probabili(HTML)
    assert len(p.partite) == 1
    partita = p.partite[0]
    assert (partita.casa, partita.trasferta) == ("Udinese", "Frosinone")
    assert (partita.modulo_casa, partita.modulo_trasferta) == ("3-4-2-1", "4-2-3-1")
    assert partita.inizio.isoformat() == "2026-12-11T19:45:00+00:00"


def test_titolari_con_percentuali():
    p = leggi_probabili(HTML)
    for squadra in ("Udinese", "Frosinone"):
        titolari = [g for g in p.giocatori if g.squadra == squadra and g.stato == TITOLARE]
        assert len(titolari) == 11
        assert all(g.p_titolare is not None for g in titolari)
    okoye = next(g for g in p.giocatori if g.nome == "Okoye")
    assert (okoye.squadra, okoye.stato, okoye.p_titolare) == ("Udinese", TITOLARE, 0.95)


def test_panchina_dubbi_indisponibili():
    p = leggi_probabili(HTML)
    zarraga = next(g for g in p.giocatori if g.nome == "Zarraga")
    assert (zarraga.stato, zarraga.p_titolare) == (PANCHINA, 0.45)
    assert next(g for g in p.giocatori if g.nome == "Ebosse").stato == DUBBIO
    gueye = next(g for g in p.giocatori if g.nome == "Gueye")
    assert gueye.stato == INDISPONIBILE
    assert "caviglia" in gueye.nota


def test_ballottaggi():
    p = leggi_probabili(HTML)
    b = next(b for b in p.ballottaggi if "Abankwah" in b.nomi)
    assert b.squadra == "Udinese"
    assert b.nomi == ["Abankwah", "Palma"]
    assert b.probabilita == [0.51, 0.49]
