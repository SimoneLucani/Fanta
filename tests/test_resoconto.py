"""Voti ufficiali (SOS Fanta), consiglio bloccato a inizio giornata e resoconto "Com'è andata"."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from fanta import resoconto as rs
from fanta.config import RUOLI, leggi_regole
from fanta.fonti import voti as fv
from fanta.fonti.sosfanta import Partita
from fanta.fonti.voti import (
    PartitaVoti, VotoGiocatore, articoli, come_dizionario, da_dizionario, data_articolo, leggi_voti, paragrafi_articolo,
)
from fanta.punteggio import calcola
from fanta.simulazione import Mondo

DATI = Path(__file__).parent / "dati"
REGOLE = leggi_regole(Path(__file__).parent.parent / "lega.json")
UTC = timezone.utc
INIZIO = datetime(2026, 12, 13, 14, 0, tzinfo=UTC)
PARTITE = [
    Partita("Inter", "Torino", INIZIO),
    Partita("Parma", "Fiorentina", INIZIO + timedelta(hours=3)),
    Partita("Atalanta", "Genoa", INIZIO + timedelta(days=1, hours=3, minutes=30)),
]


def _articolo() -> str:
    return (DATI / "voti_sosfanta.html").read_text(encoding="utf-8")


def _voti_articolo() -> dict[tuple[str, str], PartitaVoti]:
    partite = leggi_voti(paragrafi_articolo(_articolo()), PARTITE)
    return {(p.casa.lower(), p.trasferta.lower()): p for p in partite}


def _giocatore(partita: PartitaVoti, nome: str) -> VotoGiocatore:
    return next(g for g in partita.giocatori if g.nome == nome)


# --- Lettura dei voti ----------------------------------------------------------------------------------------------


def test_leggi_voti_articolo():
    voti = _voti_articolo()
    assert set(voti) == {("inter", "torino"), ("parma", "fiorentina")}
    it = voti[("inter", "torino")]
    assert (it.gol_casa, it.gol_trasferta) == (3, 3)
    inter = [g for g in it.giocatori if g.squadra == "Inter"]
    torino = [g for g in it.giocatori if g.squadra == "Torino"]
    assert len(inter) == 15 and len(torino) == 16  # 11 titolari e chi è entrato, anche dentro altre parentesi
    portiere = _giocatore(it, "Martinez Jo.")
    assert portiere.portiere and portiere.titolare and portiere.gol_subiti == 3 and portiere.voto == 5.5
    assert sum(g.portiere for g in it.giocatori) == 2
    assert _giocatore(it, "Martinez L.").gol == 2  # nome ripetuto tra i gol: doppietta
    assert _giocatore(it, "Gineitis").assist == 2
    assert _giocatore(it, "Esposito F.P.").voto == 5.5  # i punti fanno parte del nome
    spence = _giocatore(it, "Spence")
    assert not spence.titolare and spence.ammonizioni == 1
    comuzzo = _giocatore(it, "Comuzzo")
    assert comuzzo.espulsioni == 1 and comuzzo.ammonizioni == 0
    fitz = _giocatore(it, "Fitz-Jim")
    assert fitz.voto is None and not fitz.titolare  # senza voto
    assert _giocatore(it, "Fortini").voto == 5.5 and not _giocatore(it, "Fortini").titolare
    assert _giocatore(it, "Comert").voto is None

    pf = voti[("parma", "fiorentina")]
    daffara = _giocatore(pf, "Daffara")
    assert daffara.portiere and daffara.gol_subiti == 0 and daffara.rigori_parati == 1
    assert _giocatore(pf, "De Gea").gol_subiti == 1
    assert _giocatore(pf, "Mastantuono").rigori_sbagliati == 1
    valeri = _giocatore(pf, "Valeri")
    assert valeri.assist == 1 and valeri.ammonizioni == 1


def test_leggi_voti_senza_partite_e_data():
    partite = leggi_voti(paragrafi_articolo(_articolo()))
    assert [(p.casa, p.trasferta) for p in partite] == [("Inter", "Torino"), ("Parma", "Fiorentina")]
    assert data_articolo(_articolo()) == datetime(2026, 12, 13, 17, 15, 26, tzinfo=UTC)


ELENCO = """<html><body>
<a href="/voti-fantacalcio/parma-fiorentina-voti/">I voti di Parma-Fiorentina al fanta: Elphege, Daffara</a>
<a href="https://www.sosfanta.com/voti-fantacalcio/inter-torino-voti/">I voti di Inter-Torino al fanta: Lautaro</a>
<a href="/voti-fantacalcio/inter-torino-voti/">I voti di Inter-Torino al fanta: Lautaro</a>
<a href="/news/altro/">Le probabili formazioni</a>
</body></html>"""


def test_elenco_articoli():
    assert articoli(ELENCO) == [
        ("https://www.sosfanta.com/voti-fantacalcio/parma-fiorentina-voti/", "I voti di Parma-Fiorentina al fanta: Elphege, Daffara"),
        ("https://www.sosfanta.com/voti-fantacalcio/inter-torino-voti/", "I voti di Inter-Torino al fanta: Lautaro"),
    ]


def test_scarica_voti(monkeypatch):
    richieste = []

    def finto(url, **_):
        richieste.append(url)
        if url == fv.URL_VOTI:
            return ELENCO.encode()
        return _articolo().encode()

    monkeypatch.setattr(fv, "scarica", finto)
    assert set(fv.scarica_voti(PARTITE)) == {("inter", "torino"), ("parma", "fiorentina")}  # Atalanta-Genoa da giocare
    # Il primo articolo ha già tutte e due le partite: il secondo non serve.
    richieste.clear()
    assert set(fv.scarica_voti(PARTITE[:2])) == {("inter", "torino"), ("parma", "fiorentina")}
    assert len(richieste) == 2
    # Un articolo pubblicato molto prima della giornata è di un'altra giornata con le stesse squadre.
    richieste.clear()
    dopo = [Partita(p.casa, p.trasferta, p.inizio + timedelta(days=30)) for p in PARTITE]
    assert fv.scarica_voti(dopo) == {}


def test_voti_in_json():
    voti = da_dizionario(come_dizionario({("a", "b"): _voti_articolo()[("inter", "torino")]}))
    assert _giocatore(voti[("inter", "torino")], "Martinez L.").gol == 2


# --- Resoconto -------------------------------------------------------------------------------------------------------

ROSA = {  # nome -> (ruolo, squadra)
    "Daffara": ("P", "Parma"), "Martinez Jo.": ("P", "Inter"), "Carnesecchi": ("P", "Atalanta"),
    "Dimarco": ("D", "Inter"), "Coco": ("D", "Torino"), "Delprato": ("D", "Parma"), "Kolasinac": ("D", "Atalanta"),
    "Valeri": ("D", "Parma"), "Comuzzo": ("D", "Torino"), "Ranieri L.": ("D", "Fiorentina"),
    "Barella": ("C", "Inter"), "Jones C.": ("C", "Inter"), "Fitz-Jim": ("C", "Torino"), "Gineitis": ("C", "Torino"),
    "Sierro": ("C", "Parma"), "Bernabè": ("C", "Parma"), "Ederson D.S.": ("C", "Atalanta"),
    "Martinez L.": ("A", "Inter"), "Elphege": ("A", "Parma"), "Lookman": ("A", "Atalanta"),
    "Mastantuono": ("A", "Fiorentina"), "Simeone": ("A", "Torino"),
}
TITOLARI = {
    "P": ["Daffara"], "D": ["Dimarco", "Coco", "Delprato", "Kolasinac"],
    "C": ["Barella", "Jones C.", "Fitz-Jim"], "A": ["Martinez L.", "Elphege", "Lookman"],
}
PANCHINA = {
    "P": ["Martinez Jo.", "Carnesecchi"], "D": ["Valeri", "Comuzzo", "Ranieri L."],
    "C": ["Gineitis", "Sierro", "Bernabè", "Ederson D.S."], "A": ["Mastantuono", "Simeone"],
}


def _consiglio(titolari=None, panchina=None, switch=(("Jones C.", "Gineitis"),), partite=PARTITE, creato=None) -> rs.Consiglio:
    return rs.Consiglio(
        chiave=rs.chiave_giornata(partite), giornata=15, creato=(creato or INIZIO - timedelta(hours=3)).isoformat(),
        partite=[(p.casa, p.trasferta, p.inizio.isoformat()) for p in partite], modulo="4-3-3",
        titolari=titolari or TITOLARI, panchina=panchina or PANCHINA, switch=list(switch),
        punteggio=72.0, basso=60.0, alto=84.0,
        giocatori=[rs.GiocatoreConsiglio(n, r, s, s, 0.9, 6.0) for n, (r, s) in ROSA.items()],
    )


def _atalanta_genoa() -> PartitaVoti:
    g = lambda nome, voto, **x: VotoGiocatore(nome, "Atalanta", voto, True, nome == "Carnesecchi", 0, **x)  # noqa: E731
    return PartitaVoti("Atalanta", "Genoa", 2, 0, [
        g("Carnesecchi", 6.5), g("Kolasinac", 6.0), g("Ederson D.S.", 6.0), g("Lookman", 7.0, gol=2),
    ])


def test_fantavoti_veri():
    r = rs.esiti(_consiglio(), _voti_articolo(), REGOLE)
    assert r["Martinez L."].fantavoto == 13.5  # 7,5 + due gol
    assert r["Daffara"].fantavoto == 11.5  # 7,5 + rigore parato + porta inviolata
    assert "rigore parato" in r["Daffara"].eventi and "porta inviolata" in r["Daffara"].eventi
    assert r["Martinez Jo."].fantavoto == 2.5  # 5,5 - 3 gol subiti
    assert r["Comuzzo"].fantavoto == 4.5 and r["Comuzzo"].eventi == ["espulso"]
    assert r["Mastantuono"].fantavoto == 1.5  # 4,5 - rigore sbagliato
    assert r["Valeri"].fantavoto == 7.0  # 6,5 + assist - giallo
    assert r["Fitz-Jim"].stato == "senza voto" and not r["Fitz-Jim"].a_voto
    assert r["Jones C."].a_voto and not r["Jones C."].titolare  # entrato dalla panchina
    assert r["Lookman"].stato == "da giocare"


def test_resoconto_a_giornata_in_corso():
    x = rs.resoconto(_consiglio(), _voti_articolo(), REGOLE, INIZIO + timedelta(hours=6))
    posti = {p.consigliato: p for p in x.posti}
    assert posti["Jones C."].chi == "Gineitis" and posti["Jones C."].come == "switch"  # Jones non è partito titolare
    # Fitz-Jim senza voto: Gineitis è già entrato con lo switch, Sierro è senza voto, entra Bernabè.
    assert posti["Fitz-Jim"].chi == "Bernabè" and posti["Fitz-Jim"].come == "dalla panchina"
    assert posti["Kolasinac"].come == "da giocare" and posti["Lookman"].come == "da giocare"
    assert x.da_giocare == 2 and not x.completo and x.partite_con_voti == 2 and x.partite_totali == 3
    assert x.modificatore is None  # manca ancora un difensore
    assert x.punti == pytest.approx(11.5 + 5.5 + 5.5 + 6.5 + 11 + 9.5 + 5.5 + 13.5 + 10)
    assert x.massimo is None  # solo a giornata finita


def _mondo(risultati: dict[str, rs.EsitoGiocatore], nomi: list[str]) -> Mondo:
    e = [risultati[n] for n in nomi]
    colonna = lambda valori: np.array([[v] for v in valori])  # noqa: E731
    return Mondo(
        colonna([x.titolare for x in e]), colonna([x.a_voto for x in e]),
        colonna([x.voto or 0.0 for x in e]), colonna([x.fantavoto or 0.0 for x in e]),
    )


def _modello(nomi: list[str]):
    return SimpleNamespace(giocatori=[SimpleNamespace(rosa=SimpleNamespace(nome=n)) for n in nomi])


def _senza_voto(nome: str):
    def modifica(voti):
        for pv in voti.values():
            for g in pv.giocatori:
                if g.nome == nome:
                    g.voto = None
    return modifica


@pytest.mark.parametrize("titolari,panchina,switch,modifica", [
    (TITOLARI, PANCHINA, (("Jones C.", "Gineitis"),), None),
    # Barella parte titolare ma resta senza voto: lo switch non scatta e la sua riserva può entrare dalla panchina.
    (TITOLARI, PANCHINA, (("Barella", "Gineitis"),), _senza_voto("Barella")),
    ({**TITOLARI, "D": ["Dimarco", "Comuzzo", "Ranieri L.", "Kolasinac"]},
     {**PANCHINA, "D": ["Valeri", "Coco", "Delprato"]}, (), None),
    # Il portiere senza voto: entra il secondo, e il modificatore si calcola con il suo voto.
    (TITOLARI, PANCHINA, (), _senza_voto("Daffara")),
])
def test_resoconto_come_il_calcolo_della_simulazione(titolari, panchina, switch, modifica):
    voti = {**_voti_articolo(), ("atalanta", "genoa"): _atalanta_genoa()}
    if modifica:
        modifica(voti)
    consiglio = _consiglio(titolari=titolari, panchina=panchina, switch=switch)
    risultati = rs.esiti(consiglio, voti, REGOLE)
    punti, _, modificatore, da_giocare = rs.punteggio(consiglio, risultati, REGOLE)
    assert da_giocare == 0 and modificatore is not None
    # Lo stesso consiglio con il calcolo usato nella simulazione, su un'unica "simulazione" fatta dei voti veri.
    nomi = list(ROSA)
    formazione = rs.formazione_salvata(consiglio, _modello(nomi))
    esito = calcola(_mondo(risultati, nomi), formazione, REGOLE)
    assert punti == pytest.approx(float(esito.totale[0]))
    assert modificatore == pytest.approx(float(esito.modificatore[0]))


def test_resoconto_completo_e_senno_di_poi():
    voti = {**_voti_articolo(), ("atalanta", "genoa"): _atalanta_genoa()}
    x = rs.resoconto(_consiglio(), voti, REGOLE, INIZIO + timedelta(days=2))
    assert x.completo and x.da_giocare == 0
    # Daffara 7,5 e i tre migliori difensori 6,5, 6, 5,5: media 6,375 -> +1
    assert x.modificatore == 1
    assert x.punti == pytest.approx(78.5 + 6 + 13 + 1)
    assert x.massimo >= x.punti
    # Col senno di poi: i migliori di ogni ruolo, con portiere e difesa scelti insieme per il modificatore.
    assert "Martinez L." in x.formazione_massima["A"] and "Lookman" in x.formazione_massima["A"]
    assert x.formazione_massima["P"] == ["Daffara"]
    assert sum(len(v) for v in x.formazione_massima.values()) == 11


def test_formazione_salvata_rosa_cambiata():
    consiglio = _consiglio()
    assert rs.formazione_salvata(consiglio, _modello(list(ROSA))) is not None
    assert rs.formazione_salvata(consiglio, _modello([n for n in ROSA if n != "Lookman"] + ["Nuovo"])) is None


# --- Storico ---------------------------------------------------------------------------------------------------------


def test_storico_registra_trova_e_salva(tmp_path):
    voci: list[rs.Voce] = []
    rs.registra(voci, _consiglio(creato=INIZIO - timedelta(days=1)))
    # Un consiglio più recente per la stessa giornata la sostituisce, anche se l'orario della prima partita cambia.
    anticipata = [Partita(p.casa, p.trasferta, p.inizio - timedelta(hours=2)) for p in PARTITE]
    rs.registra(voci, _consiglio(partite=anticipata))
    assert len(voci) == 1 and voci[0].consiglio.chiave == anticipata[0].inizio.isoformat()
    assert rs.trova(voci, PARTITE) is voci[0]
    # Una giornata con altre partite, o la stessa ma molto più avanti, è un'altra.
    assert rs.trova(voci, [Partita("Roma", "Lazio", INIZIO), Partita("Milan", "Napoli", INIZIO)]) is None
    assert rs.trova(voci, [Partita(p.casa, p.trasferta, p.inizio + timedelta(days=150)) for p in PARTITE]) is None

    voti = _voti_articolo()
    assert rs.da_aggiornare(voci, INIZIO - timedelta(hours=3)) == []  # non ancora iniziata
    (v,) = rs.da_aggiornare(voci, INIZIO + timedelta(hours=6))
    rs.aggiorna(v, voti, REGOLE, INIZIO + timedelta(hours=6))
    assert not v.chiuso and v.resoconto.da_giocare == 2
    file = tmp_path / "storico.json"
    rs.salva_storico(voci, file)
    (letta,) = rs.carica_storico(file)
    assert letta.consiglio == v.consiglio
    assert letta.resoconto.punti == v.resoconto.punti and letta.resoconto.posti == v.resoconto.posti
    # Senza voti nuovi il resoconto resta quello di prima; qualche giorno dopo l'ultima partita si chiude.
    rs.aggiorna(letta, None, REGOLE, INIZIO + timedelta(days=2))
    assert not letta.chiuso and letta.resoconto.punti == v.resoconto.punti
    rs.aggiorna(letta, None, REGOLE, INIZIO + timedelta(days=1 + rs.GIORNI_PER_CHIUDERE, hours=6))
    assert letta.chiuso
    # Con tutti i voti si chiude subito.
    rs.aggiorna(v, {**voti, ("atalanta", "genoa"): _atalanta_genoa()}, REGOLE, INIZIO + timedelta(days=1, hours=6))
    assert v.chiuso and v.resoconto.completo


def test_storico_illeggibile(tmp_path):
    file = tmp_path / "storico.json"
    assert rs.carica_storico(file) == []
    file.write_text("non è json", encoding="utf-8")
    assert rs.carica_storico(file) == []
    file.write_text('{"versione": 999, "giornate": []}', encoding="utf-8")
    assert rs.carica_storico(file) == []


def test_consiglio_da_rapporto():
    nomi = list(ROSA)
    indice = {n: i for i, n in enumerate(nomi)}
    rapporto = SimpleNamespace(
        modulo="4-3-3", punteggio=72.0, punteggio_basso=60.0, punteggio_alto=84.0,
        titolari={r: [indice[n] for n in TITOLARI[r]] for r in RUOLI},
        panchina={r: [indice[n] for n in PANCHINA[r]] for r in RUOLI},
        switch=[(indice["Jones C."], indice["Gineitis"])],
        giocatori=[SimpleNamespace(nome=n, ruolo=r, squadra=s, gioca=s != "Atalanta", p_titolare=0.9, fv_atteso=6.0)
                   for n, (r, s) in ROSA.items()],
    )
    modello = SimpleNamespace(giocatori=[SimpleNamespace(squadra_sos=s) for _, s in ROSA.values()])
    c = rs.consiglio_da_rapporto(rapporto, modello, PARTITE, 15, INIZIO - timedelta(hours=1))
    assert c.titolari == TITOLARI and c.panchina == PANCHINA and c.switch == [("Jones C.", "Gineitis")]
    assert c.chiave == INIZIO.isoformat() and c.giornata == 15
    assert c.giocatore("Lookman").squadra_partita is None and c.giocatore("Barella").squadra_partita == "Inter"
    assert rs.consiglio_da_rapporto(rapporto, modello, [Partita("A", "B", None)]) is None


# --- Versioni del consiglio --------------------------------------------------------------------------------------------


def test_versioni_del_consiglio(tmp_path):
    t0 = INIZIO - timedelta(days=1)
    voci: list[rs.Voce] = []
    rs.registra(voci, _consiglio(creato=t0))
    assert voci[0].consiglio.invariato_dal == t0.isoformat() and voci[0].consiglio.precedenti == []
    # Stessa formazione due ore dopo: niente versione nuova, è invariata da prima.
    rs.registra(voci, _consiglio(creato=t0 + timedelta(hours=2)))
    c = voci[0].consiglio
    assert c.invariato_dal == t0.isoformat() and c.precedenti == []
    # Cambiano un difensore e lo switch: la formazione di prima resta tra le precedenti, con da quando a quando valeva.
    t2 = t0 + timedelta(hours=4)
    titolari = {**TITOLARI, "D": ["Dimarco", "Valeri", "Delprato", "Kolasinac"]}
    panchina = {**PANCHINA, "D": ["Coco", "Comuzzo", "Ranieri L."]}
    rs.registra(voci, _consiglio(titolari, panchina, switch=(("Barella", "Sierro"),), creato=t2))
    c = voci[0].consiglio
    assert c.invariato_dal == t2.isoformat()
    (v,) = c.precedenti
    assert (v.dal, v.al) == (t0.isoformat(), t2.isoformat())
    assert rs.differenze(v, c) == ["Valeri al posto di Coco", "switch Barella ⇄ Sierro invece di Jones C. ⇄ Gineitis"]
    # Si salvano e si rileggono uguali.
    file = tmp_path / "storico.json"
    rs.salva_storico(voci, file)
    (letta,) = rs.carica_storico(file)
    assert letta.consiglio == c
    # Si tengono solo le ultime versioni.
    for k in range(rs.MAX_VERSIONI + 2):
        switch = (("Barella", "Sierro"),) if k % 2 else (("Jones C.", "Gineitis"),)
        rs.registra(voci, _consiglio(switch=switch, creato=t2 + timedelta(hours=k + 1)))
    assert len(voci[0].consiglio.precedenti) == rs.MAX_VERSIONI


def test_storico_senza_versioni(tmp_path):
    """Gli storici salvati prima delle versioni si leggono lo stesso."""
    from dataclasses import asdict
    import json

    d = asdict(_consiglio())
    del d["invariato_dal"], d["precedenti"]
    file = tmp_path / "storico.json"
    file.write_text(json.dumps({"versione": rs.VERSIONE, "giornate": [{"consiglio": d}]}), encoding="utf-8")
    (letta,) = rs.carica_storico(file)
    assert letta.consiglio.precedenti == [] and letta.consiglio.invariato_dal is None
    # Al giro dopo, con la stessa formazione, è invariata da quando era stata calcolata.
    nuovo = _consiglio(creato=INIZIO - timedelta(hours=1))
    rs.registra([letta], nuovo)
    assert nuovo.invariato_dal == d["creato"] and nuovo.precedenti == []


def test_differenze():
    prima = _consiglio()
    dopo = _consiglio(
        titolari={**TITOLARI, "D": ["Dimarco", "Coco", "Delprato"], "C": ["Barella", "Jones C.", "Fitz-Jim", "Sierro"]},
        panchina={**PANCHINA, "D": ["Kolasinac", "Valeri", "Comuzzo", "Ranieri L."],
                  "C": ["Bernabè", "Gineitis", "Ederson D.S."]},
        switch=(),
    )
    dopo.modulo = "3-4-3"
    assert rs.differenze(prima, dopo) == [
        "modulo 3-4-3 invece di 4-3-3", "esce Kolasinac", "entra Sierro",
        "nessuno switch (prima Jones C. ⇄ Gineitis)", "ordine della panchina (centrocampisti)",
    ]
    assert rs.differenze(dopo, prima)[-2] == "switch Jones C. ⇄ Gineitis (prima nessuno)"
    assert not rs.stessa_formazione(prima, dopo) and rs.stessa_formazione(prima, _consiglio())
    # L'ordine dei titolari non conta, quello della panchina sì.
    rovesciati = _consiglio(titolari={**TITOLARI, "A": TITOLARI["A"][::-1]})
    assert rs.stessa_formazione(prima, rovesciati) and rs.differenze(prima, rovesciati) == []
    girata = _consiglio(panchina={**PANCHINA, "A": PANCHINA["A"][::-1]})
    assert rs.differenze(prima, girata) == ["ordine della panchina (attaccanti)"]
