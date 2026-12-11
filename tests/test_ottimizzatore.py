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
