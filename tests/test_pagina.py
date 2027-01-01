"""Rapporto e pagina web: si costruiscono da una giornata simulata piccola, senza scaricare niente."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from fanta.cli import eta_massima_quote, prossimo_giro, quote_da_scaricare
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
    return _giornata_e_dati()[0]


def _giornata_e_dati():
    """Il rapporto di una giornata piccola, con modello, simulazioni e risultato da cui è fatto."""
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
    r = crea(
        risultato, modello, mondo, [partita], REGOLE, ott.alternative(risultato.formazione),
        adesso=INIZIO - timedelta(days=1), info=["info di prova"],
    )
    return r, modello, mondo, risultato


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


def test_quote_fresche_prima_della_giornata():
    partite = [Partita("A", "B", INIZIO), Partita("C", "D", INIZIO + timedelta(days=2))]
    assert eta_massima_quote(partite, INIZIO - timedelta(hours=10), 20) == 20
    assert eta_massima_quote(partite, INIZIO - timedelta(minutes=45), 20) == 1  # ultimo giro: quote dell'ultima ora
    assert eta_massima_quote(partite, INIZIO + timedelta(hours=1), 20) == 20  # giornata iniziata


def test_prossimo_giro():
    partite = [Partita("A", "B", INIZIO + timedelta(days=2)), Partita("C", "D", INIZIO)]
    ultimo = INIZIO - timedelta(minutes=45)  # 45 minuti prima della prima partita
    assert prossimo_giro(partite, INIZIO - timedelta(hours=30)) == ultimo
    assert prossimo_giro(partite, INIZIO - timedelta(hours=2)) == ultimo
    assert prossimo_giro(partite, INIZIO - timedelta(hours=37.6)) == ultimo  # come il 31/12/2026, giro alle 22:52
    assert prossimo_giro(partite, INIZIO - timedelta(days=4)) == ultimo
    assert prossimo_giro(partite, INIZIO - timedelta(days=6)) is None  # giornata lontana: bastano i giri programmati
    assert prossimo_giro(partite, INIZIO - timedelta(minutes=50)) is None  # questo è già l'ultimo giro
    assert prossimo_giro(partite, INIZIO + timedelta(hours=1)) is None  # giornata iniziata
    assert prossimo_giro([Partita("A", "B", None)], INIZIO) is None


def _con_storico(r, bloccata: bool, giornate: int = 1):
    """Il rapporto con il consiglio salvato e i voti veri: tutti 6,5, il portiere con la porta inviolata."""
    from types import SimpleNamespace

    from fanta import resoconto as rs
    from fanta.fonti.voti import PartitaVoti, VotoGiocatore
    from fanta.rapporto import giornate_giocate

    modello = SimpleNamespace(giocatori=[SimpleNamespace(squadra_sos="Casa") for _ in r.giocatori])
    voci = []
    for k in range(giornate):
        prima = INIZIO - timedelta(days=7 * k)
        partite = [Partita("Casa", "Fuori", prima), Partita(f"Altra{k}", "Squadra", prima + timedelta(days=1))]
        consiglio = rs.consiglio_da_rapporto(r, modello, partite, 15 - k, prima - timedelta(hours=3))
        voti = PartitaVoti("Casa", "Fuori", 1, 0, [
            VotoGiocatore(g.nome, "Casa", 6.5, True, g.ruolo == "P" and g.indice == r.titolari["P"][0], 0) for g in r.giocatori
        ])
        voce = rs.Voce(consiglio)
        rs.aggiorna(voce, {("casa", "fuori"): voti}, REGOLE, prima + timedelta(hours=3))
        voci.append(voce)
    r.storico = giornate_giocate(voci, INIZIO + timedelta(hours=3))
    r.bloccata = r.giornata_iniziata = bloccata
    return r


def test_pagina_giornata_bloccata(tmp_path):
    r = _con_storico(_giornata(), bloccata=True)
    x = r.storico[0].resoconto
    assert not x.completo and x.partite_con_voti == 1 and x.da_giocare == 0
    scrivi(r, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Com&#x27;è andata" in html or "Com'è andata" in html
    assert "prima della prima partita" in html and "punti finora" in html
    assert "voto 6,5" in html  # i voti veri sul campo
    assert "Scelte quasi equivalenti" not in html and "<h2>Moduli</h2>" not in html and "<h2>Previsione</h2>" not in html
    assert "<b>Strano</b>" not in html


def test_pagina_giornata_scorsa_e_storico(tmp_path):
    r = _con_storico(_giornata(), bloccata=False, giornate=2)
    assert [g.titolo.split(" · ")[0] for g in r.storico] == ["Giornata 15", "Giornata 14"]
    scrivi(r, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Giornata 15 · sab 12/12" in html and "Le giornate" in html
    assert "Scelte quasi equivalenti" in html  # il consiglio per la prossima giornata resta tutto


def test_pagina_ricalcolata(tmp_path):
    r = _giornata()
    r.giornata_iniziata = r.ricalcolata = True
    scrivi(r, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "ricalcolata a giornata in corso" in html


def test_versioni_del_consiglio_sulla_pagina(tmp_path):
    from fanta import resoconto as rs
    from fanta.cli import confronta_versioni
    from fanta.rapporto import ora

    r, modello, mondo, risultato = _giornata_e_dati()
    partite = [Partita("Casa", "Fuori", INIZIO)]
    adesso = rs.consiglio_da_rapporto(r, modello, partite, 16, INIZIO - timedelta(days=1))
    # Prima il consiglio era uguale ma con un altro switch (o senza): un giro dopo è cambiato.
    prima = rs.consiglio_da_rapporto(r, modello, partite, 16, INIZIO - timedelta(days=2))
    d, c = prima.titolari["D"][0], prima.panchina["D"][0]
    prima.switch = [] if adesso.switch else [(d, c)]
    voci: list[rs.Voce] = []
    rs.registra(voci, prima)
    rs.registra(voci, adesso)
    assert adesso.invariato_dal == adesso.creato and len(adesso.precedenti) == 1
    r.versioni = confronta_versioni(adesso, modello, mondo, REGOLE, risultato.formazione)
    r.invariato_dal = ora(INIZIO - timedelta(days=1))
    (v,) = r.versioni
    assert len(v.differenze) == 1 and "switch" in v.differenze[0]
    assert v.perdita is not None and v.perdita >= 0 and v.conviene == (v.perdita >= 0.3)
    scrivi(r, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Formazione cambiata ven 11/12" in html and "Rispetto a quella consigliata prima (dal gio 10/12" in html
    # Con la rosa cambiata non si può confrontare: si dice di inserirla da capo.
    altra = rs.Versione(prima.creato, adesso.creato, prima.modulo, {**prima.titolari, "P": ["Nuovo"]}, prima.panchina, [])
    adesso.precedenti = [altra]
    (v,) = confronta_versioni(adesso, modello, mondo, REGOLE, risultato.formazione)
    assert v.perdita is None and v.conviene


def test_formazione_invariata_e_avvisi(tmp_path):
    r = _giornata()
    r.invariato_dal = "gio 10/12 18:00"
    r.ultimo_giro, r.ultimo_giro_iso = "sab 12/12 14:15", (INIZIO - timedelta(minutes=45)).isoformat()
    scrivi(r, tmp_path, repo="utente/fanta")
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Formazione invariata dal gio 10/12 18:00" in html
    assert f'data-quando="{INIZIO.isoformat()}"' in html  # quanto manca alla consegna
    assert 'data-ultimo-giro="2026-12-12T13:15:00+00:00"' in html and "previsto per sab 12/12 14:15" in html
    for caso in ("ultimo", "partenza", "fermo"):
        assert f'data-caso="{caso}" hidden' in html
    assert html.count("utente/fanta/actions/workflows/consiglio.yml") == 4  # tre avvisi e la sezione Aggiornare
    # A giornata iniziata, o senza il workflow, niente avvisi sugli aggiornamenti.
    r.giornata_iniziata = True
    scrivi(r, tmp_path)
    assert 'class="allarmi"' not in (tmp_path / "index.html").read_text(encoding="utf-8")
    r = _giornata()
    scrivi(r, tmp_path)
    assert 'class="allarmi"' not in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_panchina_sotto_il_campo_e_schede_dei_giocatori(tmp_path):
    r = _giornata()
    scrivi(r, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    # La panchina sta nel riquadro del campo, prima delle altre sezioni.
    assert html.index('class="campo"') < html.index('class="panca-campo"') < html.index("Tutta la rosa")
    for ruolo in "PDCA":
        for i in r.panchina[ruolo]:
            assert f'class="panchinaro" data-g="{i}"' in html
    # Ogni giocatore della rosa ha la sua scheda, e chi è in campo si può toccare.
    for g in r.giocatori:
        assert f'<dialog class="foglio" id="g-{g.indice}"' in html
    for i in (i for v in r.titolari.values() for i in v):
        assert f'data-g="{i}"' in html
    assert "Ammonizione" in html and "Se prende voto" in html
    g = next(g for g in r.giocatori if g.ruolo != "P" and g.p_voto > 0)
    assert g.p_gol_se_gioca is not None and g.p_gol_se_gioca >= g.p_gol
    assert g.p_giallo_se_gioca is not None and g.fv_basso <= g.fv_se_gioca <= g.fv_alto


def test_schede_e_formazione_da_copiare(tmp_path):
    from fanta.pagina import testo_leghe

    r = _giornata()
    scrivi(r, tmp_path)
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    # Barra di schede in basso, una vista per scheda.
    assert '<nav class="schede-nav"' in html
    for nome in ("formazione", "previsione", "partite", "rosa", "altro"):
        assert f'data-tab="{nome}"' in html and f'data-vista="{nome}"' in html
    # Riquadro per Leghe con il testo da copiare: tutti i titolari e tutta la panchina.
    assert "<h2>Da inserire su Leghe</h2>" in html and 'data-copia="testo-leghe"' in html
    testo = testo_leghe(r)
    assert testo.startswith(f"Modulo {r.modulo}")
    for i in [i for v in r.titolari.values() for i in v] + [i for v in r.panchina.values() for i in v]:
        assert r.g(i).nome in testo
    # A giornata bloccata non c'è più niente da inserire.
    b = _con_storico(_giornata(), bloccata=True)
    scrivi(b, tmp_path)
    assert "<h2>Da inserire su Leghe</h2>" not in (tmp_path / "index.html").read_text(encoding="utf-8")


def test_campo_e_panchina_mostrano_il_fantavoto_se_gioca():
    """Il numero grande è il fantavoto previsto se gioca, non la media con 0 quando non gioca."""
    import re

    from fanta.pagina import _campo, _num, _panchina

    r = _giornata()
    for html, indici in ((_campo(r), [i for v in r.titolari.values() for i in v]),
                         (_panchina(r), [i for v in r.panchina.values() for i in v])):
        for i in indici:
            g = r.g(i)
            m = re.search(rf'data-g="{i}"[^>]*>.*?<span class="fv[^"]*">([^<]+)</span>', html)
            assert m and m.group(1) == _num(g.fv_se_gioca), g.nome
    assert "0 quando non gioca" not in _panchina(r)


def test_tre_risultati_piu_probabili():
    import re

    from fanta.pagina import _partite

    r = _giornata()
    p = r.partite[0]
    assert len(p.risultati) == 3 and p.risultati[0] == (p.risultato, p.p_risultato)
    probabilita = [x for _, x in p.risultati]
    assert probabilita == sorted(probabilita, reverse=True) and len({x for x, _ in p.risultati}) == 3
    html = _partite(r)
    assert len(re.findall(r"\d-\d <i>\d+%</i>", re.search(r'class="risultati">(.*?)</div>', html).group(1))) == 3


def test_scheda_mostra_cosa_dice_fotmob():
    from fanta.pagina import _affidabilita, _scheda_giocatore
    from fanta.affidabilita import Riga, RigaFotmob

    r = _giornata()
    g = r.g(0)
    g.fotmob, g.p_titolare_sos, g.p_titolare = "infortunato (rientro: Early January 2027)", 0.75, 0.4
    html = _scheda_giocatore(r, g, {})
    assert "Su FotMob" in html and "infortunato (rientro: Early January 2027) · titolare 75% → 40%" in html
    g.fotmob = ""
    assert "Su FotMob" not in _scheda_giocatore(r, g, {})
    r.affidabilita = [Riga("titolare 75%", 10, 0.7, 0.73)]
    r.affidabilita_fotmob = [RigaFotmob("fuori dalla probabile", 5, 0.6, 0.2)]
    assert "fuori dalla probabile" in _affidabilita(r)
