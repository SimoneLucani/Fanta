"""Affidabilità delle probabili: conteggi dai voti ufficiali e correzione delle percentuali di SOS Fanta."""

import json

import pytest

from fanta import affidabilita as af
from fanta.config import GiocatoreRosa
from fanta.fonti.sosfanta import GiocatoreProbabile, Partita, Probabili
from fanta.fonti.voti import PartitaVoti, VotoGiocatore
from fanta.modello import P_SUBENTRA_BALLOTTAGGIO, ParametriGiocatore, _applica_probabili

CHIAVE = "2026-12-18T17:30:00+00:00"


def _probabili() -> Probabili:
    giocatori = [GiocatoreProbabile(f"Casa {i}", "Casa", "titolare", 0.95) for i in range(10)]
    giocatori += [
        GiocatoreProbabile("Rossi", "Casa", "titolare", 0.51),
        GiocatoreProbabile("Bianchi", "Casa", "panchina", 0.49),
        GiocatoreProbabile("Verdi", "Casa", "panchina", 0.05),
        GiocatoreProbabile("Neri", "Casa", "indisponibile", None),
    ]
    giocatori += [GiocatoreProbabile(f"Fuori {i}", "Fuori", "titolare", 0.95) for i in range(11)]
    return Probabili([Partita("Casa", "Fuori", None)], giocatori, [])


def _voto(nome, squadra, titolare=True, voto=6.0):
    return VotoGiocatore(nome, squadra, voto, titolare, portiere=False, gol_subiti=0)


def _voti(titolari_fuori: int = 11) -> dict:
    # Casa: dei 95% ne partono 9 su 10, il ballottaggio lo vince Bianchi (49%), Rossi entra e prende voto.
    casa = [_voto(f"Casa {i}", "Casa") for i in range(9)] + [_voto("Bianchi", "Casa"), _voto("Verdi", "Casa")]
    casa += [_voto("Rossi", "Casa", titolare=False), _voto("Casa 9", "Casa", titolare=False, voto=None)]
    fuori = [_voto(f"Fuori {i}", "Fuori") for i in range(titolari_fuori)]
    return {("casa", "fuori"): PartitaVoti("Casa", "Fuori", 1, 0, casa + fuori)}


def test_fascia():
    assert af.fascia("titolare", 0.95) == "titolare 95%"
    assert af.fascia("panchina", 0.49) == "panchina 49%"
    assert af.fascia("dubbio", None) == "dubbio"


def test_conta_dai_voti_ufficiali():
    aff = af.Affidabilita()
    af.registra_probabili(aff, CHIAVE, _probabili())
    assert af.conta(aff, CHIAVE, _voti()) == 25
    t95 = aff.fasce["titolare 95%"]
    assert (t95.giocatori, t95.titolari, t95.entrati) == (21, 20, 0)  # Casa 9 è entrato ma senza voto
    assert (aff.fasce["titolare 51%"].titolari, aff.fasce["titolare 51%"].entrati) == (0, 1)
    assert aff.fasce["panchina 49%"].titolari == 1
    assert aff.fasce["panchina 5%"].titolari == 1
    assert aff.fasce["indisponibile"].titolari == 0
    assert aff.giornate == [CHIAVE]
    # La stessa partita non si conta due volte.
    assert af.conta(aff, CHIAVE, _voti()) == 0
    assert aff.fasce["titolare 95%"].giocatori == 21


def test_voti_incompleti_non_si_contano():
    aff = af.Affidabilita()
    af.registra_probabili(aff, CHIAVE, _probabili())
    assert af.conta(aff, CHIAVE, _voti(titolari_fuori=7)) == 0  # mancano titolari: si riprova al giro dopo
    assert aff.fasce == {} and aff.giornate == []
    assert af.conta(aff, CHIAVE, _voti()) == 25
    assert af.conta(aff, "altra giornata", _voti()) == 0  # senza probabili salvate non si conta niente


def test_correzione_delle_percentuali():
    aff = af.Affidabilita()
    assert aff.p_titolare("titolare", 0.95, 0.95) == 0.95  # senza dati: quella di SOS Fanta
    aff.fasce["titolare 95%"] = af.Conteggio(giocatori=160, titolari=136, entrati=8)
    p = aff.p_titolare("titolare", 0.95, 0.95)
    assert p == pytest.approx((136 + af.PESO_SOS * 0.95) / (160 + af.PESO_SOS))
    assert 0.85 < p < 0.95  # tra quella vera (85%) e quella di SOS Fanta
    assert aff.p_subentra("titolare", 0.95, 0.45) == pytest.approx((8 + af.PESO_SOS * 0.45) / (24 + af.PESO_SOS))
    assert aff.p_titolare("panchina", 0.49, 0.49) == 0.49  # fascia senza dati


def test_si_applica_al_modello():
    aff = af.Affidabilita()
    aff.fasce["titolare 51%"] = af.Conteggio(giocatori=120, titolari=90, entrati=20)
    par = ParametriGiocatore(rosa=GiocatoreRosa("Rossi", "C", "Casa"))
    _applica_probabili(par, _probabili(), "Casa", aff)
    assert par.p_titolare == pytest.approx(aff.p_titolare("titolare", 0.51, 0.51))
    assert par.p_titolare > 0.6
    assert par.p_subentra == pytest.approx(aff.p_subentra("titolare", 0.51, P_SUBENTRA_BALLOTTAGGIO))
    senza = ParametriGiocatore(rosa=GiocatoreRosa("Rossi", "C", "Casa"))
    _applica_probabili(senza, _probabili(), "Casa", af.Affidabilita())
    assert senza.p_titolare == 0.51  # senza dati resta quella di SOS Fanta


def test_riepilogo():
    aff = af.Affidabilita()
    af.registra_probabili(aff, CHIAVE, _probabili())
    af.conta(aff, CHIAVE, _voti())
    righe = af.riepilogo(aff, {"indisponibile": 0.0})
    assert [r.fascia for r in righe] == [
        "titolare 95%", "titolare 51%", "panchina 49%", "panchina 5%", "indisponibile",
    ]
    assert righe[0].giocatori == 21 and righe[0].titolari == pytest.approx(20 / 21)


def test_salva_e_carica(tmp_path):
    file, probabili = tmp_path / "affidabilita.json", tmp_path / "probabili.json"
    aff = af.Affidabilita()
    af.registra_probabili(aff, CHIAVE, _probabili())
    af.conta(aff, CHIAVE, _voti())
    af.salva(aff, file, probabili)
    assert "Casa 0" not in file.read_text(encoding="utf-8")  # il file pubblicato ha solo i conteggi
    letta = af.carica(file, probabili)
    assert letta.fasce == aff.fasce and letta.giornate == aff.giornate and letta.in_attesa == aff.in_attesa
    af.chiudi(letta, CHIAVE)
    assert letta.in_attesa == {}


def test_file_illeggibile(tmp_path):
    file = tmp_path / "affidabilita.json"
    file.write_text("{non è json", encoding="utf-8")
    assert af.carica(file, tmp_path / "manca.json").fasce == {}
    file.write_text(json.dumps({"versione": 999, "fasce": {"x": {"giocatori": 1}}}), encoding="utf-8")
    assert af.carica(file, tmp_path / "manca.json").fasce == {}


def test_tiene_poche_giornate_in_attesa():
    aff = af.Affidabilita()
    for giorno in range(10, 17):
        af.registra_probabili(aff, f"2026-12-{giorno}T14:00:00+00:00", _probabili())
    assert len(aff.in_attesa) == af.MAX_IN_ATTESA
    assert min(aff.in_attesa) == "2026-12-13T14:00:00+00:00"
