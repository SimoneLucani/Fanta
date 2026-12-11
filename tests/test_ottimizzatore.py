from pathlib import Path

import numpy as np

from fanta.config import GiocatoreRosa, leggi_regole
from fanta.modello import ModelloGiornata, ParametriGiocatore
from fanta.ottimizzatore import Ottimizzatore
from fanta.simulazione import Mondo

REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")


def _modello(ruoli: list[str]) -> ModelloGiornata:
    giocatori = [ParametriGiocatore(rosa=GiocatoreRosa(f"G{i}", r, "Squadra")) for i, r in enumerate(ruoli)]
    return ModelloGiornata(giocatori, {}, [], [])


def test_sceglie_i_migliori_e_lo_switch_sul_ballottaggio():
    n = 4000
    rng = np.random.default_rng(0)
    ruoli = ["P", "P"] + ["D"] * 6 + ["C"] * 6 + ["A"] * 5
    k = len(ruoli)
    titolare = np.ones((k, n), dtype=bool)
    fantavoto = np.full((k, n), 6.0)
    voto = np.full((k, n), 6.0)

    # Attaccanti 14 e 15: in ballottaggio, ne parte solo uno e fa 10; l'altro entra a partita in corso e fa 6.
    # Senza switch, quando il titolare scelto entra dalla panchina prende 6 e la sostituzione non scatta.
    parte_14 = rng.random(n) < 0.5
    titolare[14], titolare[15] = parte_14, ~parte_14
    fantavoto[14] = np.where(parte_14, 10.0, 6.0)
    fantavoto[15] = np.where(parte_14, 6.0, 10.0)
    # Attaccante 16: titolare fisso da 8. Attaccanti 17 e 18: titolari fissi da 6.5.
    fantavoto[16] = 8.0
    fantavoto[17] = fantavoto[18] = 6.5
    # Centrocampista 8 molto forte: deve giocare.
    fantavoto[8] = 9.0
    ha_voto = titolare.copy()
    ha_voto[14] = ha_voto[15] = True

    mondo = Mondo(titolare, ha_voto, voto, fantavoto * ha_voto)
    risultato = Ottimizzatore(mondo, _modello(ruoli), REGOLE).migliore()
    f = risultato.formazione

    assert 8 in f.titolari["C"]
    assert 16 in f.titolari["A"]
    # Uno dei due del ballottaggio è titolare e ha lo switch sull'altro: così uno dei due da 10 gioca sempre.
    in_campo = [x for x in (14, 15) if x in f.titolari["A"]]
    assert len(in_campo) == 1
    assert f.switch == {in_campo[0]: 29 - in_campo[0]}


def test_alternative_quasi_equivalenti():
    n = 2000
    ruoli = ["P", "P"] + ["D"] * 5 + ["C"] * 5 + ["A"] * 4
    k = len(ruoli)
    titolare = np.ones((k, n), dtype=bool)
    fantavoto = np.full((k, n), 6.0)
    voto = np.full((k, n), 6.0)
    fantavoto[12:15] = 8.0  # tre attaccanti forti...
    fantavoto[15] = 7.9  # ...e un quarto quasi uguale: è un'alternativa equivalente
    fantavoto[1] = 4.0  # portiere di riserva scarso: non è un'alternativa
    titolare[11] = False  # centrocampista che non gioca: non è un'alternativa, anche con lo switch
    modello = _modello(ruoli)
    for i, g in enumerate(modello.giocatori):
        g.p_titolare = 0.0 if i == 11 else 0.95
    mondo = Mondo(titolare, titolare.copy(), voto, fantavoto * titolare)
    ott = Ottimizzatore(mondo, modello, REGOLE)
    f = ott.migliore().formazione
    alternative = ott.alternative(f)
    assert {(a.dentro, round(a.differenza, 2)) for a in alternative if a.dentro == 15} == {(15, -0.1)}
    assert all(a.dentro not in (1, 11) for a in alternative)
