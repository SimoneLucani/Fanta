"""Com'è andata: il consiglio dato prima della giornata, rifatto con i voti ufficiali.

Prima della prima partita il programma salva il consiglio (formazione, panchina, switch, partite della giornata)
nello storico (.cache/storico.json). A giornata iniziata la formazione resta quella salvata: va consegnata prima
della prima partita, e le partite già giocate non devono cambiarla. Con i voti ufficiali di Leghe
(fanta/fonti/voti.py) si calcolano i punti veri con le regole della lega (switch, sostituzioni ruolo per ruolo,
modificatore) e la formazione migliore col senno di poi.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from itertools import combinations
from pathlib import Path

from fanta.config import RUOLI, Regole
from fanta.fonti.sosfanta import Partita
from fanta.fonti.voti import PartitaVoti, VotoGiocatore
from fanta.nomi import abbina, chiave_squadra, normalizza
from fanta.rete import CARTELLA_CACHE

VERSIONE = 1
FILE_STORICO = CARTELLA_CACHE / "storico.json"
GIORNI_PER_CHIUDERE = 3  # tanti giorni dopo l'ultima partita il resoconto non si aggiorna più
MAX_STORICO = 60  # giornate tenute nello storico
MAX_VERSIONI = 10  # formazioni consigliate prima, per la stessa giornata, tenute nello storico
NOMI_RUOLI = {"P": "portieri", "D": "difensori", "C": "centrocampisti", "A": "attaccanti"}


@dataclass
class GiocatoreConsiglio:
    nome: str
    ruolo: str
    squadra: str  # quella della rosa
    squadra_partita: str | None  # come nelle partite della giornata; None se la sua squadra non gioca
    p_titolare: float
    fv_atteso: float


@dataclass
class Versione:
    """Una formazione consigliata prima per la stessa giornata, poi cambiata da un giro successivo."""

    dal: str  # da quando era il consiglio, in UTC
    al: str  # quando è stata sostituita, in UTC
    modulo: str
    titolari: dict[str, list[str]]  # ruolo -> nomi
    panchina: dict[str, list[str]]  # ruolo -> nomi, in ordine di ingresso
    switch: list[tuple[str, str]]  # (titolare, riserva)


@dataclass
class Consiglio:
    """Il consiglio dato prima della giornata (l'ultimo prima della prima partita)."""

    chiave: str  # inizio della prima partita, in UTC: identifica la giornata
    giornata: int | None  # numero della giornata di Serie A, se noto
    creato: str  # quando è stato calcolato, in UTC
    partite: list[tuple[str, str, str | None]]  # casa, trasferta, inizio in UTC
    modulo: str
    titolari: dict[str, list[str]]  # ruolo -> nomi
    panchina: dict[str, list[str]]  # ruolo -> nomi, in ordine di ingresso
    switch: list[tuple[str, str]]  # (titolare, riserva)
    punteggio: float
    basso: float
    alto: float
    giocatori: list[GiocatoreConsiglio]
    # Da quando la formazione è questa (stessi titolari, switch e panchina), in UTC; None negli storici di prima.
    invariato_dal: str | None = None
    precedenti: list[Versione] = field(default_factory=list)  # formazioni consigliate prima, dalla più vecchia

    def giocatore(self, nome: str) -> GiocatoreConsiglio | None:
        return next((g for g in self.giocatori if g.nome == nome), None)

    def partite_sos(self) -> list[Partita]:
        return [Partita(c, t, datetime.fromisoformat(i) if i else None) for c, t, i in self.partite]

    def inizio(self) -> datetime:
        return datetime.fromisoformat(self.chiave)

    def fine(self) -> datetime:
        inizi = [datetime.fromisoformat(i) for _, _, i in self.partite if i]
        return max(inizi) if inizi else self.inizio()


@dataclass
class EsitoGiocatore:
    """Com'è andata a un giocatore della rosa."""

    nome: str
    ruolo: str
    stato: str  # "a voto", "senza voto", "non ha giocato", "da giocare", "non gioca"
    titolare: bool  # è partito titolare
    voto: float | None
    fantavoto: float | None
    eventi: list[str] = field(default_factory=list)  # "gol", "assist", "ammonito", ...

    @property
    def a_voto(self) -> bool:
        return self.fantavoto is not None

    @property
    def da_giocare(self) -> bool:
        return self.stato == "da giocare"


@dataclass
class Posto:
    """Un posto degli 11 consigliati: chi ha preso il voto e quanto ha fatto."""

    ruolo: str
    consigliato: str
    chi: str | None  # lui, la riserva dello switch o chi è entrato dalla panchina; None se nessuno
    come: str  # "titolare", "switch", "dalla panchina", "da giocare", "nessuno"
    voto: float | None
    fantavoto: float | None
    eventi: list[str] = field(default_factory=list)


@dataclass
class Resoconto:
    punti: float  # punti della formazione consigliata (finora, se mancano partite)
    completo: bool  # tutte le partite giocate e tutti i voti pubblicati
    da_giocare: int  # posti degli 11 che aspettano ancora una partita o i suoi voti
    partite_con_voti: int
    partite_totali: int
    modificatore: float | None  # None finché portiere e difensori non hanno tutti il voto
    posti: list[Posto]
    giocatori: list[EsitoGiocatore]  # tutta la rosa
    massimo: float | None = None  # la formazione migliore col senno di poi, a giornata finita
    modulo_massimo: str | None = None
    formazione_massima: dict[str, list[str]] | None = None
    aggiornato: str = ""  # quando, in UTC


@dataclass
class Voce:
    """Una giornata dello storico."""

    consiglio: Consiglio
    resoconto: Resoconto | None = None
    chiuso: bool = False  # non si aggiorna più


# --- Consiglio ----------------------------------------------------------------------------------------------------


def chiave_giornata(partite: list[Partita]) -> str | None:
    inizi = [p.inizio for p in partite if p.inizio]
    return min(inizi).astimezone(timezone.utc).isoformat() if inizi else None


def consiglio_da_rapporto(rapporto, modello, partite: list[Partita], giornata: int | None = None,
                          adesso: datetime | None = None) -> Consiglio | None:
    """Il consiglio del rapporto, da salvare prima dell'inizio della giornata."""
    chiave = chiave_giornata(partite)
    if chiave is None:
        return None
    nome = lambda i: rapporto.giocatori[i].nome  # noqa: E731
    return Consiglio(
        chiave=chiave, giornata=giornata, creato=(adesso or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
        partite=[(p.casa, p.trasferta, p.inizio.astimezone(timezone.utc).isoformat() if p.inizio else None) for p in partite],
        modulo=rapporto.modulo,
        titolari={r: [nome(i) for i in rapporto.titolari[r]] for r in RUOLI},
        panchina={r: [nome(i) for i in rapporto.panchina[r]] for r in RUOLI},
        switch=[(nome(a), nome(b)) for a, b in rapporto.switch],
        punteggio=rapporto.punteggio, basso=rapporto.punteggio_basso, alto=rapporto.punteggio_alto,
        giocatori=[
            GiocatoreConsiglio(g.nome, g.ruolo, g.squadra, x.squadra_sos if g.gioca else None, g.p_titolare, g.fv_atteso)
            for g, x in zip(rapporto.giocatori, modello.giocatori)
        ],
    )


def stessa_formazione(a: Consiglio | Versione, b: Consiglio | Versione) -> bool:
    """Stesso modulo, stessi titolari, stessi switch e stessa panchina nello stesso ordine: su Leghe non c'è niente da cambiare."""
    return (
        a.modulo == b.modulo
        and all(set(a.titolari[r]) == set(b.titolari[r]) and a.panchina[r] == b.panchina[r] for r in RUOLI)
        and {tuple(s) for s in a.switch} == {tuple(s) for s in b.switch}
    )


def _elenco(nomi: list[str]) -> str:
    return nomi[0] if len(nomi) == 1 else ", ".join(nomi[:-1]) + " e " + nomi[-1]


def _switch(switch) -> str:
    return ", ".join(f"{a} ⇄ {b}" for a, b in switch)


def differenze(prima: Consiglio | Versione, dopo: Consiglio | Versione) -> list[str]:
    """Cosa cambiare su Leghe per passare dalla formazione `prima` a `dopo`."""
    cambi = []
    if prima.modulo != dopo.modulo:
        cambi.append(f"modulo {dopo.modulo} invece di {prima.modulo}")
    for r in RUOLI:
        entrano = [n for n in dopo.titolari[r] if n not in prima.titolari[r]]
        escono = [n for n in prima.titolari[r] if n not in dopo.titolari[r]]
        if len(entrano) == len(escono):
            cambi += [f"{e} al posto di {u}" for e, u in zip(entrano, escono)]
            continue
        if entrano:
            cambi.append(f"{'entra' if len(entrano) == 1 else 'entrano'} {_elenco(entrano)}")
        if escono:
            cambi.append(f"{'esce' if len(escono) == 1 else 'escono'} {_elenco(escono)}")
    vecchi, nuovi = {tuple(s) for s in prima.switch}, {tuple(s) for s in dopo.switch}
    if vecchi != nuovi:
        if nuovi and vecchi:
            cambi.append(f"switch {_switch(dopo.switch)} invece di {_switch(prima.switch)}")
        elif nuovi:
            cambi.append(f"switch {_switch(dopo.switch)} (prima nessuno)")
        else:
            cambi.append(f"nessuno switch (prima {_switch(prima.switch)})")
    # Panchina: conta l'ordine di chi era in panchina anche prima (chi entra o esce dagli 11 è già detto sopra).
    ruoli = []
    for r in RUOLI:
        comuni = set(prima.panchina[r]) & set(dopo.panchina[r])
        if [n for n in prima.panchina[r] if n in comuni] != [n for n in dopo.panchina[r] if n in comuni]:
            ruoli.append(NOMI_RUOLI[r])
    if ruoli:
        cambi.append(f"ordine della panchina ({_elenco(ruoli)})")
    return cambi


def formazione_salvata(consiglio: Consiglio | Versione, modello):
    """La Formazione del consiglio salvato, con gli indici dei giocatori di `modello` (None se la rosa è cambiata)."""
    from fanta.punteggio import Formazione

    indici: dict[str, int] = {}
    for i, g in enumerate(modello.giocatori):
        indici.setdefault(g.rosa.nome, i)
    nomi = [n for r in RUOLI for n in consiglio.titolari[r] + consiglio.panchina[r]]
    if any(n not in indici for n in nomi) or len(set(nomi)) != len(modello.giocatori):
        return None
    modulo = tuple(int(x) for x in consiglio.modulo.split("-"))
    return Formazione(
        modulo=modulo,
        titolari={r: [indici[n] for n in consiglio.titolari[r]] for r in RUOLI},
        panchina={r: [indici[n] for n in consiglio.panchina[r]] for r in RUOLI},
        switch={indici[a]: indici[b] for a, b in consiglio.switch},
    )


# --- Voti veri ------------------------------------------------------------------------------------------------------


def fantavoto(v: VotoGiocatore, ruolo: str, regole: Regole) -> float | None:
    if v.voto is None:
        return None
    fv = (
        v.voto
        + v.gol * regole.bonus_gol[ruolo]
        + v.assist * regole.bonus_assist
        + v.ammonizioni * regole.malus_ammonizione
        + v.espulsioni * regole.malus_espulsione
        + v.rigori_parati * regole.bonus_rigore_parato
        + v.rigori_sbagliati * regole.malus_rigore_sbagliato
        + v.autogol * regole.malus_autogol
    )
    if ruolo == "P":
        fv += v.gol_subiti * regole.malus_gol_subito + (regole.bonus_porta_inviolata if v.gol_subiti == 0 else 0.0)
    return fv


def _eventi(v: VotoGiocatore, ruolo: str) -> list[str]:
    eventi = []
    for n, una, piu in ((v.gol, "gol", "gol"), (v.assist, "assist", "assist"), (v.rigori_parati, "rigore parato", "rigori parati"),
                        (v.rigori_sbagliati, "rigore sbagliato", "rigori sbagliati"), (v.autogol, "autogol", "autogol")):
        if n:
            eventi.append(una if n == 1 else f"{n} {piu}")
    if v.espulsioni:
        eventi.append("espulso")
    elif v.ammonizioni:
        eventi.append("ammonito")
    if ruolo == "P" and v.voto is not None:
        eventi.append("porta inviolata" if v.gol_subiti == 0 else ("1 gol subito" if v.gol_subiti == 1 else f"{v.gol_subiti} gol subiti"))
    return eventi


def esiti(consiglio: Consiglio, voti: dict[tuple[str, str], PartitaVoti], regole: Regole) -> dict[str, EsitoGiocatore]:
    """Com'è andata a ogni giocatore della rosa, con i voti delle partite già pubblicati."""
    per_squadra: dict[str, list[VotoGiocatore]] = {}
    for pv in voti.values():
        for g in pv.giocatori:
            per_squadra.setdefault(chiave_squadra(g.squadra), []).append(g)
    risultato = {}
    for g in consiglio.giocatori:
        if not g.squadra_partita:
            risultato[g.nome] = EsitoGiocatore(g.nome, g.ruolo, "non gioca", False, None, None)
            continue
        candidati = per_squadra.get(chiave_squadra(g.squadra_partita))
        if candidati is None:
            risultato[g.nome] = EsitoGiocatore(g.nome, g.ruolo, "da giocare", False, None, None)
            continue
        nomi = [c.nome for c in candidati]
        indice = next((i for i, n in enumerate(nomi) if normalizza(n) == normalizza(g.nome)), None)
        if indice is None:
            indice = abbina(g.nome, nomi).indice
        if indice is None:
            risultato[g.nome] = EsitoGiocatore(g.nome, g.ruolo, "non ha giocato", False, None, None)
            continue
        v = candidati[indice]
        fv = fantavoto(v, g.ruolo, regole)
        risultato[g.nome] = EsitoGiocatore(
            g.nome, g.ruolo, "a voto" if fv is not None else "senza voto", v.titolare, v.voto, fv, _eventi(v, g.ruolo),
        )
    return risultato


def _modificatore(voto_portiere: float | None, voti_difensori: list[float], regole: Regole) -> float:
    if not regole.modificatore_attivo or voto_portiere is None or len(voti_difensori) < regole.modificatore_difensori_minimi:
        return 0.0
    media = (voto_portiere + sum(sorted(voti_difensori, reverse=True)[:3])) / 4
    for soglia, punti in regole.modificatore_fasce:
        if media >= soglia:
            return float(punti)
    return 0.0


def punteggio(consiglio: Consiglio, risultati: dict[str, EsitoGiocatore], regole: Regole) -> tuple[float, list[Posto], float | None, int]:
    """Punti veri del consiglio con le regole della lega, come fanta/punteggio.py: switch (scatta se il titolare
    non parte titolare), poi sostituzioni ruolo per ruolo in ordine di panchina, poi modificatore.
    Chi aspetta ancora la sua partita tiene il posto (conta 0 finché non ha il voto)."""
    switch = dict(consiglio.switch)
    posti: list[Posto] = []
    totale, da_giocare = 0.0, 0
    voti_ruolo: dict[str, list[float | None]] = {}  # voto di ogni posto; None se in attesa
    for r in RUOLI:
        usati: set[str] = set()
        scelti = []
        for s in consiglio.titolari[r]:
            e = risultati[s]
            b = switch.get(s)
            if b is not None and not e.da_giocare and not e.titolare:
                usati.add(b)
                scelti.append((s, b, "switch"))
            else:
                scelti.append((s, s, "titolare"))
        voti_ruolo[r] = []
        for s, chi, come in scelti:
            e = risultati[chi]
            if not e.da_giocare and not e.a_voto:
                chi, come = None, "nessuno"
                for b in consiglio.panchina[r]:
                    if b in usati:  # già entrato, o riserva di uno switch scattato
                        continue
                    eb = risultati[b]
                    if eb.da_giocare:  # entra lui se prende voto: si vedrà quando avrà giocato
                        usati.add(b)
                        chi, come = b, "da giocare"
                        break
                    if eb.a_voto:
                        usati.add(b)
                        chi, come = b, "dalla panchina"
                        break
                e = risultati[chi] if chi else None
            if e is not None and e.da_giocare:
                come = "da giocare"
            if come == "da giocare":
                da_giocare += 1
                posti.append(Posto(r, s, chi, come, None, None))
                voti_ruolo[r].append(None)
                continue
            if e is None:
                posti.append(Posto(r, s, None, "nessuno", None, None))
                continue
            totale += e.fantavoto
            posti.append(Posto(r, s, chi, come, e.voto, e.fantavoto, list(e.eventi)))
            voti_ruolo[r].append(e.voto)
    modificatore: float | None
    if any(v is None for r in ("P", "D") for v in voti_ruolo[r]):
        modificatore = None
    else:
        portiere = voti_ruolo["P"][0] if voti_ruolo["P"] else None
        modificatore = _modificatore(portiere, voti_ruolo["D"], regole)
        totale += modificatore
    return totale, posti, modificatore, da_giocare


def col_senno_di_poi(consiglio: Consiglio, risultati: dict[str, EsitoGiocatore], regole: Regole, moduli: list[tuple[int, int, int]]):
    """La formazione con più punti tra quelle possibili, sapendo già i voti: (punti, modulo, formazione)."""
    per_ruolo = {r: sorted((e for e in risultati.values() if e.ruolo == r and e.a_voto), key=lambda e: -e.fantavoto) for r in RUOLI}
    migliore = None
    for d, c, a in moduli:
        # Portiere e difensori insieme, per il modificatore; centrocampisti e attaccanti: i migliori.
        meglio_difesa = None
        difensori = per_ruolo["D"]
        for p in per_ruolo["P"] or [None]:
            for scelta in combinations(difensori, min(d, len(difensori))):
                punti = sum(e.fantavoto for e in scelta) + (p.fantavoto if p else 0.0)
                punti += _modificatore(p.voto if p else None, [e.voto for e in scelta], regole)
                if meglio_difesa is None or punti > meglio_difesa[0]:
                    meglio_difesa = (punti, p, scelta)
        resto = per_ruolo["C"][:c] + per_ruolo["A"][:a]
        punti = meglio_difesa[0] + sum(e.fantavoto for e in resto)
        if migliore is None or punti > migliore[0] + 1e-9:
            _, p, difesa = meglio_difesa
            migliore = (punti, f"{d}-{c}-{a}", {
                "P": [p.nome] if p else [], "D": [e.nome for e in difesa],
                "C": [e.nome for e in per_ruolo["C"][:c]], "A": [e.nome for e in per_ruolo["A"][:a]],
            })
    return migliore


def resoconto(consiglio: Consiglio, voti: dict[tuple[str, str], PartitaVoti], regole: Regole,
              adesso: datetime | None = None) -> Resoconto:
    risultati = esiti(consiglio, voti, regole)
    punti, posti, modificatore, da_giocare = punteggio(consiglio, risultati, regole)
    chiavi = {(chiave_squadra(c), chiave_squadra(t)) for c, t, _ in consiglio.partite}
    con_voti = sum(1 for k in chiavi if k in voti)
    completo = con_voti == len(chiavi)
    r = Resoconto(
        punti=punti, completo=completo, da_giocare=da_giocare, partite_con_voti=con_voti, partite_totali=len(chiavi),
        modificatore=modificatore, posti=posti, giocatori=list(risultati.values()),
        aggiornato=(adesso or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(),
    )
    if completo:
        massimo = col_senno_di_poi(consiglio, risultati, regole, regole.moduli)
        if massimo:
            r.massimo, r.modulo_massimo, r.formazione_massima = massimo
    return r


# --- Storico ---------------------------------------------------------------------------------------------------------


def _versione(d: dict) -> Versione:
    d = dict(d)
    d["switch"] = [tuple(x) for x in d["switch"]]
    return Versione(**d)


def _consiglio(d: dict) -> Consiglio:
    d = dict(d)
    d["partite"] = [tuple(x) for x in d["partite"]]
    d["switch"] = [tuple(x) for x in d["switch"]]
    d["giocatori"] = [GiocatoreConsiglio(**g) for g in d["giocatori"]]
    d["precedenti"] = [_versione(x) for x in d.get("precedenti", [])]
    return Consiglio(**d)


def _resoconto(d: dict | None) -> Resoconto | None:
    if not d:
        return None
    d = dict(d)
    d["posti"] = [Posto(**p) for p in d["posti"]]
    d["giocatori"] = [EsitoGiocatore(**g) for g in d["giocatori"]]
    return Resoconto(**d)


def carica_storico(file: Path = FILE_STORICO) -> list[Voce]:
    try:
        dati = json.loads(Path(file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if dati.get("versione") != VERSIONE:
        return []
    voci = []
    for v in dati.get("giornate", []):
        try:
            voci.append(Voce(_consiglio(v["consiglio"]), _resoconto(v.get("resoconto")), bool(v.get("chiuso"))))
        except (KeyError, TypeError, ValueError):
            continue
    return voci


def salva_storico(voci: list[Voce], file: Path = FILE_STORICO) -> None:
    voci = sorted(voci, key=lambda v: v.consiglio.chiave)[-MAX_STORICO:]
    Path(file).parent.mkdir(parents=True, exist_ok=True)
    dati = {"versione": VERSIONE, "giornate": [asdict(v) for v in voci]}
    Path(file).write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")


def _incontri(partite) -> set[tuple[str, str]]:
    return {(chiave_squadra(c), chiave_squadra(t)) for c, t in partite}


def trova(voci: list[Voce], partite: list[Partita]) -> Voce | None:
    """La giornata dello storico con queste partite: almeno metà in comune e la prima partita a meno di tre settimane.
    Non si usa l'orario della prima partita da solo perché può cambiare (anticipi, rinvii)."""
    cercate = _incontri((p.casa, p.trasferta) for p in partite)
    inizi = [p.inizio for p in partite if p.inizio]
    migliore, comuni_max = None, 0
    for v in voci:
        if inizi and abs(v.consiglio.inizio() - min(inizi)) > timedelta(days=21):
            continue
        comuni = len(cercate & _incontri((c, t) for c, t, _ in v.consiglio.partite))
        if comuni > comuni_max:
            migliore, comuni_max = v, comuni
    if migliore is not None and 2 * comuni_max >= min(len(cercate), len(migliore.consiglio.partite)):
        return migliore
    return None


def registra(voci: list[Voce], consiglio: Consiglio) -> None:
    """Salva il consiglio di una giornata non ancora iniziata, al posto di quello salvato prima per la stessa giornata.
    Se la formazione è cambiata, quella di prima resta tra le versioni precedenti (con da quando a quando valeva)."""
    esistente = trova(voci, consiglio.partite_sos())
    if esistente:
        prima = esistente.consiglio
        dal = prima.invariato_dal or prima.creato
        if stessa_formazione(prima, consiglio):
            consiglio.invariato_dal, consiglio.precedenti = dal, list(prima.precedenti)
        else:
            vecchia = Versione(dal, consiglio.creato, prima.modulo, prima.titolari, prima.panchina, list(prima.switch))
            consiglio.invariato_dal = consiglio.creato
            consiglio.precedenti = (list(prima.precedenti) + [vecchia])[-MAX_VERSIONI:]
        esistente.consiglio, esistente.resoconto, esistente.chiuso = consiglio, None, False
    else:
        consiglio.invariato_dal = consiglio.invariato_dal or consiglio.creato
        voci.append(Voce(consiglio))


def da_aggiornare(voci: list[Voce], adesso: datetime) -> list[Voce]:
    """Le giornate iniziate il cui resoconto può ancora cambiare."""
    return [v for v in voci if not v.chiuso and v.consiglio.inizio() <= adesso]


def aggiorna(v: Voce, voti: dict[tuple[str, str], PartitaVoti] | None, regole: Regole, adesso: datetime) -> None:
    """Rifà il resoconto con i voti pubblicati (None: voti non disponibili, si tiene quello di prima). Il resoconto si
    chiude quando ci sono i voti di tutte le partite, o qualche giorno dopo l'ultima (ad esempio per una partita rinviata)."""
    if voti is not None:
        v.resoconto = resoconto(v.consiglio, voti, regole, adesso)
    if (v.resoconto is not None and v.resoconto.completo) or adesso > v.consiglio.fine() + timedelta(days=GIORNI_PER_CHIUDERE):
        v.chiuso = True
