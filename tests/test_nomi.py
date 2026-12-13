import pytest

from fanta.nomi import abbina, chiave_squadra

INTER = ["Lautaro Martínez", "Josep Martínez", "Francesco Pio Esposito", "Marcus Thuram"]


@pytest.mark.parametrize(
    "nome, atteso",
    [
        ("Martinez Jo.", "Josep Martínez"),
        ("Martinez L.", "Lautaro Martínez"),
        ("Lautaro", "Lautaro Martínez"),
        ("Esposito F.P.", "Francesco Pio Esposito"),
        ("Thuram", "Marcus Thuram"),
    ],
)
def test_abbina_inter(nome, atteso):
    risultato = abbina(nome, INTER)
    assert risultato.indice is not None
    assert INTER[risultato.indice] == atteso


@pytest.mark.parametrize(
    "nome, candidati, atteso",
    [
        ("Milinkovic-Savic V.", ["Vanja Milinković-Savić", "Alex Meret"], "Vanja Milinković-Savić"),
        ("Floriani Mussolini", ["Romano Floriani", "Mattia Zaccagni"], "Romano Floriani"),
        ("Delprato", ["Enrico Del Prato", "Adrián Bernabé"], "Enrico Del Prato"),
        ("Gudmundsson A.", ["Albert Guðmundsson", "Andrea Colpani"], "Albert Guðmundsson"),
        ("Ndicka", ["Evan N'Dicka", "Mile Svilar"], "Evan N'Dicka"),
        ("Traorè Hj.", ["Hamed Traorè", "Junior Messias"], "Hamed Traorè"),
    ],
)
def test_abbina_varianti(nome, candidati, atteso):
    assert candidati[abbina(nome, candidati).indice] == atteso


def test_ambiguo_e_assente():
    r = abbina("Martinez", INTER)
    assert r.indice is None and len(r.ambigui) == 2
    r = abbina("Barella", INTER)
    assert r.indice is None and r.ambigui == []


def test_chiave_squadra():
    assert chiave_squadra("Internazionale") == chiave_squadra("Inter")
    assert chiave_squadra("Hellas Verona") == chiave_squadra("Verona")
