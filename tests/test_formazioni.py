"""Formazioni e indisponibili di FotMob, e il loro incrocio con le probabili di SOS Fanta."""

import json
from pathlib import Path

import pytest

from fanta import affidabilita as af
from fanta.config import GiocatoreRosa
from fanta.fonti import formazioni as fm
from fanta.fonti.sosfanta import GiocatoreProbabile, Partita, Probabili
from fanta.fonti.voti import PartitaVoti, VotoGiocatore
from fanta.modello import ParametriGiocatore, _applica_formazioni

DATI = json.loads((Path(__file__).parent / "dati" / "formazioni_fotmob.json").read_text(encoding="utf-8"))


def test_formazione_probabile():
    f = fm.leggi(DATI["probabile"])
    assert f.tipo == "probabile"
    assert len(f.casa.titolari) == 11 and len(f.trasferta.titolari) == 11
    assert f.casa.panchina == []
    portiere = f.casa.titolari[0][1]
    assert fm.stato(f, "Braga", portiere) == (fm.TITOLARE_PROBABILE, "")
    assert fm.stato(f, "Braga", "Nessuno Inventato", id_fotmob=1)[0] == fm.FUORI_PROBABILE


def test_solo_indisponibili_prima_delle_formazioni():
    f = fm.leggi(DATI["indisponibili"])
    assert f.tipo == ""
    assert f.casa.titolari == [] and f.trasferta.titolari == []
    assert fm.stato(f, "Sassuolo", "Berardi") == (fm.SQUALIFICATO, "")
    assert fm.stato(f, "Sassuolo", "Leysen") == (fm.INFORTUNATO, "Out for season")
    assert fm.stato(f, "Sassuolo", "Boloca")[0] == fm.IN_DUBBIO  # "Back in training"
    assert fm.stato(f, "Inter", "Carlos Augusto")[0] == fm.INFORTUNATO
    # Chi non è tra gli indisponibili: FotMob non dice niente.
    assert fm.stato(f, "Inter", "Lautaro") == ("", "")
    assert fm.stato(f, "Juventus", "Vlahovic") == ("", "")  # squadra non di questa partita


def test_ultima_formazione_non_conta():
    f = fm.leggi(DATI["ultima"])
    assert f.tipo == ""
    assert f.casa.titolari == [] and f.casa.panchina == []


def test_formazione_ufficiale():
    f = fm.leggi(DATI["ufficiale"])
    assert f.tipo == "ufficiale"
    assert len(f.casa.panchina) >= 7
    titolare_id, _ = f.casa.titolari[3]
    riserva_id, riserva = f.casa.panchina[0]
    assert fm.stato(f, "Lecce", "chiunque", titolare_id)[0] == fm.TITOLARE_UFFICIALE
    assert fm.stato(f, "Lecce", riserva)[0] == fm.PANCHINA_UFFICIALE
    assert fm.stato(f, "Lecce", "Falcone")[0] == fm.TITOLARE_UFFICIALE
    assert fm.stato(f, "Lecce", "Ilic")[0] == fm.INFORTUNATO
    # Non convocato solo se lo si cerca per id: un nome che non si trova può essere scritto in un altro modo.
    assert fm.stato(f, "Lecce", "Nessuno Inventato", id_fotmob=1)[0] == fm.NON_CONVOCATO
    assert fm.stato(f, "Lecce", "Nessuno Inventato") == ("", "")


def _par(p_titolare=0.75, p_subentra=0.2, stato_sos="titolare", id_fotmob=None, nome="Berardi", squadra="Sassuolo"):
    partita = Partita("Inter", "Sassuolo", None)
    par = ParametriGiocatore(GiocatoreRosa(nome, "A", squadra), partita=partita, squadra_sos=squadra)
    par.p_titolare, par.p_subentra, par.stato_sos, par.p_sos, par.id_fotmob = (
        p_titolare, p_subentra, stato_sos, p_titolare, id_fotmob)
    return par


def _formazioni(nome):
    f = fm.leggi(DATI[nome])
    return {("inter", "sassuolo"): f}


def test_squalificato_per_fotmob():
    par = _par()
    _applica_formazioni(par, _formazioni("indisponibili"), af.Affidabilita())
    assert par.stato_fotmob == fm.SQUALIFICATO
    assert par.p_titolare_sos == pytest.approx(0.75)
    assert par.p_titolare == pytest.approx(0.13, abs=0.005)  # 75% spostato di -3 in log-odds
    assert par.p_subentra == pytest.approx(0.2 * 0.0498, abs=0.001)
    assert any("FotMob" in a for a in par.avvisi)


def test_senza_notizie_fotmob_non_cambia_niente():
    par = _par(nome="Pinamonti")
    _applica_formazioni(par, _formazioni("indisponibili"), af.Affidabilita())
    assert (par.p_titolare, par.p_subentra, par.p_titolare_sos, par.stato_fotmob) == (0.75, 0.2, None, "")
    par = _par()
    _applica_formazioni(par, {}, af.Affidabilita())
    assert par.p_titolare == 0.75


def test_formazione_ufficiale_e_una_certezza():
    f = fm.leggi(DATI["ufficiale"])
    form = {("inter", "sassuolo"): f}
    f.trasferta.nome = "Sassuolo"  # la usiamo come se fosse quella del Sassuolo
    titolare_id = f.trasferta.titolari[5][0]
    par = _par(p_titolare=0.3, id_fotmob=titolare_id, nome="Qualcuno")
    _applica_formazioni(par, form, af.Affidabilita())
    assert par.p_titolare == 1.0 and par.stato_fotmob == fm.TITOLARE_UFFICIALE
    panchina_id = f.trasferta.panchina[0][0]
    par = _par(p_titolare=0.9, id_fotmob=panchina_id, nome="Qualcuno")
    _applica_formazioni(par, form, af.Affidabilita())
    assert (par.p_titolare, par.p_subentra) == (0.0, 0.2)
    par = _par(p_titolare=0.9, id_fotmob=1, nome="Qualcuno")
    _applica_formazioni(par, form, af.Affidabilita())
    assert (par.p_titolare, par.p_subentra, par.stato_fotmob) == (0.0, 0.0, fm.NON_CONVOCATO)


def test_incroci_contati_e_usati():
    giocatori = [GiocatoreProbabile(f"Casa {i}", "Casa", "titolare", 0.75) for i in range(11)]
    giocatori += [GiocatoreProbabile(f"Fuori {i}", "Fuori", "titolare", 0.95) for i in range(11)]
    probabili = Probabili([Partita("Casa", "Fuori", None)], giocatori, [])
    aff = af.Affidabilita()
    fotmob = {("Casa", f"Casa {i}"): fm.FUORI_PROBABILE for i in range(5)}
    af.registra_probabili(aff, "g", probabili, fotmob)
    # Dei 5 "fuori dalla probabile" ne parte solo 1; gli altri 6 partono tutti.
    voti = [VotoGiocatore(f"Casa {i}", "Casa", 6.0, True, False, 0) for i in range(4, 11)]
    voti += [VotoGiocatore(f"Riserva {i}", "Casa", 6.0, True, False, 0) for i in range(4)]
    voti += [VotoGiocatore(f"Fuori {i}", "Fuori", 6.0, True, False, 0) for i in range(11)]
    assert af.conta(aff, "g", {("casa", "fuori"): PartitaVoti("Casa", "Fuori", 0, 0, voti)}) == 22
    c = aff.incroci[af.incrocio("titolare 75%", fm.FUORI_PROBABILE)]
    assert (c.giocatori, c.titolari) == (5, 1)
    assert aff.fasce["titolare 75%"].giocatori == 11  # i conteggi di SOS Fanta restano quelli di prima
    # Con i conteggi la probabilità si avvicina a quella vera (1 su 5), partendo da quella con lo spostamento.
    p = aff.p_titolare_incrocio("titolare 75%", fm.FUORI_PROBABILE, 0.65)
    assert p == pytest.approx((1 + 40 * 0.65) / (5 + 40))
    righe = af.riepilogo_fotmob(aff, {})
    assert [(r.stato, r.giocatori) for r in righe] == [(fm.FUORI_PROBABILE, 5)]
    assert righe[0].titolari == pytest.approx(0.2)


def test_incroci_salvati_e_ricaricati(tmp_path):
    aff = af.Affidabilita()
    aff.incroci["titolare 95% · FotMob squalificato"] = af.Conteggio(3, 0, 0)
    af.salva(aff, tmp_path / "a.json", tmp_path / "p.json")
    letta = af.carica(tmp_path / "a.json", tmp_path / "p.json")
    assert letta.incroci == aff.incroci
    # Le probabili salvate prima, senza lo stato FotMob, si contano ancora.
    vecchie = {"g": {"giocatori": [["Casa", "Rossi", "titolare", 0.9]], "contate": []}}
    (tmp_path / "p.json").write_text(json.dumps(vecchie), encoding="utf-8")
    letta = af.carica(tmp_path / "a.json", tmp_path / "p.json")
    voti = [VotoGiocatore("Rossi", "Casa", 6.0, True, False, 0)] + [
        VotoGiocatore(f"Casa {i}", "Casa", 6.0, True, False, 0) for i in range(10)]
    voti += [VotoGiocatore(f"Fuori {i}", "Fuori", 6.0, True, False, 0) for i in range(11)]
    assert af.conta(letta, "g", {("casa", "fuori"): PartitaVoti("Casa", "Fuori", 0, 0, voti)}) == 1
