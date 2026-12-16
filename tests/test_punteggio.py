"""Test delle regole di punteggio su situazioni costruite a mano (una sola simulazione)."""

from pathlib import Path

import numpy as np
import pytest

from fanta.config import leggi_regole
from fanta.punteggio import Formazione, calcola
from fanta.simulazione import Mondo

REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")

# Rosa di prova: indici dei giocatori per ruolo.
P = [0, 1]
D = [2, 3, 4, 5, 6, 7]
C = [8, 9, 10, 11, 12]
A = [13, 14, 15]
N_GIOCATORI = 16


def mondo(voti: dict[int, float], titolari: set[int] | None = None, fantavoti: dict[int, float] | None = None) -> Mondo:
    """Chi è in `voti` prende quel voto; chi non c'è è senza voto. Il fantavoto è uguale al voto se non indicato."""
    fantavoti = fantavoti or {}
    titolari = set(voti) if titolari is None else titolari
    t = np.array([[i in titolari] for i in range(N_GIOCATORI)])
    ha = np.array([[i in voti] for i in range(N_GIOCATORI)])
    v = np.array([[voti.get(i, 0.0)] for i in range(N_GIOCATORI)])
    fv = np.array([[fantavoti.get(i, voti.get(i, 0.0))] for i in range(N_GIOCATORI)])
    return Mondo(t, ha, v, fv)


def formazione_442(switch=None) -> Formazione:
    return Formazione(
        (4, 4, 2),
        {"P": [0], "D": [2, 3, 4, 5], "C": [8, 9, 10, 11], "A": [13, 14]},
        {"P": [1], "D": [6, 7], "C": [12], "A": [15]},
        switch or {},
    )


def tutti(voto=6.0):
    return {i: voto for i in range(N_GIOCATORI)}


def test_tutti_a_voto():
    # 11 giocatori da 6 = 66; media difesa 6.0 -> modificatore +1
    esito = calcola(mondo(tutti()), formazione_442(), REGOLE)
    assert esito.totale[0] == pytest.approx(67.0)
    assert esito.modificatore[0] == 1
    assert esito.in_campo[0] == 11


def test_sostituzione_in_ordine_di_panchina():
    voti = tutti()
    del voti[2]  # titolare D senza voto
    voti[6], voti[7] = 5.0, 7.0
    esito = calcola(mondo(voti), formazione_442(), REGOLE)
    # Entra il primo della panchina (6, voto 5), non il migliore (7).
    # 65 punti + modificatore: (6 + 6 + 6 + 6) / 4 = 6 -> +1
    assert esito.totale[0] == pytest.approx(65 + 1)


def test_salta_la_riserva_senza_voto():
    voti = tutti()
    del voti[2]
    del voti[6]
    voti[7] = 7.0
    esito = calcola(mondo(voti), formazione_442(), REGOLE)
    assert esito.in_campo[0] == 11
    assert esito.totale[0] == pytest.approx(66 - 6 + 7 + 1)  # migliori 3 difensori: 7,6,6 + portiere 6 -> 6.25


def test_niente_cambio_modulo():
    # Mancano due difensori e in panchina c'è un solo difensore: si gioca in 10 anche se c'è un centrocampista libero.
    voti = tutti()
    for i in (2, 3, 7):
        del voti[i]
    esito = calcola(mondo(voti), formazione_442(), REGOLE)
    assert esito.in_campo[0] == 10
    assert esito.totale[0] == pytest.approx(60)  # e senza 4 difensori il modificatore non scatta
    assert esito.modificatore[0] == 0


def test_switch_scatta_se_non_titolare():
    voti = tutti()
    voti[8], voti[12] = 6.0, 8.0
    titolari = set(voti) - {8}  # 8 entra a partita in corso: ha voto ma non era titolare
    esito = calcola(mondo(voti, titolari), formazione_442(switch={8: 12}), REGOLE)
    assert esito.totale[0] == pytest.approx(66 - 6 + 8 + 1)


def test_switch_non_scatta_se_titolare():
    voti = tutti()
    voti[12] = 8.0
    del voti[9]  # un altro centrocampista senza voto: la riserva dello switch resta disponibile in panchina
    esito = calcola(mondo(voti), formazione_442(switch={8: 12}), REGOLE)
    assert esito.totale[0] == pytest.approx(66 - 6 + 8 + 1)


def test_switch_con_riserva_senza_voto_passa_alla_panchina():
    voti = tutti()
    del voti[12]  # la riserva dello switch non gioca
    titolari = set(voti) - {8}
    voti.pop(8)
    esito = calcola(mondo(voti, titolari), formazione_442(switch={8: 12}), REGOLE)
    # Nessun altro centrocampista in panchina: si gioca in 10.
    assert esito.in_campo[0] == 10


def test_riserva_dello_switch_non_entra_al_posto_di_un_altro_titolare():
    voti = tutti()
    voti[12] = 8.0
    del voti[8]  # il primo centrocampista non prende voto
    titolari = set(voti) - {11}  # 11 entra a partita in corso: scatta lo switch con 12
    esito = calcola(mondo(voti, titolari), formazione_442(switch={11: 12}), REGOLE)
    # 12 gioca al posto di 11 e non può entrare anche al posto di 8: nessun altro centrocampista, si gioca in 10.
    assert esito.in_campo[0] == 10
    assert esito.totale[0] == pytest.approx(66 - 6 - 6 + 8 + 1)


@pytest.mark.parametrize(
    "voto_portiere, voti_difesa, punti",
    [
        (6.5, [7.0, 7.0, 6.5, 5.0], 3),  # (6.5 + 7 + 7 + 6.5) / 4 = 6.75
        (7.0, [7.0, 7.0, 7.0, 4.0], 6),  # 7.0
        (5.5, [6.0, 6.0, 6.0, 6.0], 0),  # 5.875
        (6.0, [6.5, 6.5, 6.0, 6.0], 1),  # 6.25
    ],
)
def test_modificatore_difesa(voto_portiere, voti_difesa, punti):
    voti = tutti()
    voti[0] = voto_portiere
    for i, v in zip([2, 3, 4, 5], voti_difesa):
        voti[i] = v
    esito = calcola(mondo(voti), formazione_442(), REGOLE)
    assert esito.modificatore[0] == punti


def test_modificatore_usa_voto_non_fantavoto():
    voti = tutti()
    # Un difensore segna: fantavoto 9, ma il voto è 6 e il modificatore resta +1.
    esito = calcola(mondo(voti, fantavoti={2: 9.0}), formazione_442(), REGOLE)
    assert esito.modificatore[0] == 1
    assert esito.totale[0] == pytest.approx(66 + 3 + 1)
