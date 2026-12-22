"""Quanto ci prendono le probabili formazioni di SOS Fanta, misurato sulle giornate giocate.

Prima di ogni giornata, insieme al consiglio, si salvano stato e percentuale di titolarità di tutti i giocatori delle
probabili (resta l'ultima versione prima della prima partita, quella su cui si basa il consiglio). Quando escono i voti
ufficiali di una partita si guarda chi è partito titolare davvero e chi, partito dalla panchina, è entrato prendendo
voto. I conteggi per fascia ("titolare 95%", "panchina 49%", "dubbio", ...) correggono le probabilità delle giornate
successive: la percentuale di SOS Fanta vale come PESO_SOS giocatori osservati, quindi con pochi dati conta soprattutto
lei e poi, giornata dopo giornata, sempre più quello che è successo davvero.

Insieme alla fascia di SOS Fanta si salva cosa diceva FotMob del giocatore (formazione probabile o ufficiale,
indisponibili): i conteggi per combinazione ("titolare 75% · FotMob fuori dalla probabile", `incroci`) correggono
nello stesso modo gli spostamenti che FotMob dà alle percentuali di SOS Fanta (`modello.SPOSTAMENTO_FOTMOB`).

Le probabili salvate restano solo nella cache (sono di SOS Fanta); i conteggi sono anche sulla pagina pubblicata,
così il workflow li riprende da lì se la cache si perde.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from fanta.fonti.sosfanta import Probabili
from fanta.fonti.voti import PartitaVoti
from fanta.nomi import abbina, chiave_squadra
from fanta.rete import CARTELLA_CACHE

FILE = CARTELLA_CACHE / "affidabilita.json"  # conteggi: si possono pubblicare
FILE_PROBABILI = CARTELLA_CACHE / "probabili_al_blocco.json"  # probabili in attesa dei voti: solo nella cache
VERSIONE = 1
PESO_SOS = 40  # la percentuale di SOS Fanta vale come tanti giocatori osservati
TITOLARI_MINIMI = 11  # una squadra si conta solo se nei voti ci sono tutti i suoi titolari
MAX_IN_ATTESA = 4  # giornate di probabili tenute in attesa dei voti


def fascia(stato: str, p: float | None) -> str:
    """La fascia di un giocatore delle probabili: per esempio "titolare 95%", "panchina 49%" o "dubbio"."""
    return f"{stato} {round(p * 100)}%" if p is not None else stato


def incrocio(fascia_sos: str, stato_fotmob: str) -> str:
    return f"{fascia_sos} · FotMob {stato_fotmob}"


@dataclass
class Conteggio:
    giocatori: int = 0
    titolari: int = 0  # partiti titolari davvero
    entrati: int = 0  # non partiti titolari, entrati a partita in corso e a voto

    @property
    def panchina(self) -> int:
        return self.giocatori - self.titolari


@dataclass
class Affidabilita:
    fasce: dict[str, Conteggio] = field(default_factory=dict)
    giornate: list[str] = field(default_factory=list)  # giornate (chiave del consiglio) con partite già contate
    # Per giornata: "giocatori" [[squadra, nome, stato, p, stato FotMob], ...] e "contate" [[casa, trasferta], ...]
    # (chiavi squadra).
    in_attesa: dict[str, dict] = field(default_factory=dict)
    incroci: dict[str, Conteggio] = field(default_factory=dict)  # per fascia di SOS Fanta e stato FotMob

    def p_titolare(self, stato: str, p_sos: float | None, predefinita: float) -> float:
        """Probabilità di partire titolare per chi SOS Fanta mette in questa fascia, corretta con i dati raccolti."""
        c = self.fasce.get(fascia(stato, p_sos))
        if c is None or c.giocatori == 0:
            return predefinita
        return (c.titolari + PESO_SOS * predefinita) / (c.giocatori + PESO_SOS)

    def p_subentra(self, stato: str, p_sos: float | None, predefinita: float) -> float:
        """Probabilità di entrare e prendere voto partendo dalla panchina, corretta con i dati raccolti."""
        c = self.fasce.get(fascia(stato, p_sos))
        if c is None or c.panchina == 0:
            return predefinita
        return (c.entrati + PESO_SOS * predefinita) / (c.panchina + PESO_SOS)

    def p_titolare_incrocio(self, fascia_sos: str, stato_fotmob: str, predefinita: float) -> float:
        """Come p_titolare, per chi è nella fascia di SOS Fanta `fascia_sos` e per cui FotMob dice `stato_fotmob`."""
        c = self.incroci.get(incrocio(fascia_sos, stato_fotmob))
        if c is None or c.giocatori == 0:
            return predefinita
        return (c.titolari + PESO_SOS * predefinita) / (c.giocatori + PESO_SOS)

    def p_subentra_incrocio(self, fascia_sos: str, stato_fotmob: str, predefinita: float) -> float:
        c = self.incroci.get(incrocio(fascia_sos, stato_fotmob))
        if c is None or c.panchina == 0:
            return predefinita
        return (c.entrati + PESO_SOS * predefinita) / (c.panchina + PESO_SOS)

    def giocatori_contati(self) -> int:
        return sum(c.giocatori for c in self.fasce.values())


@dataclass
class Riga:
    fascia: str  # come la dà SOS Fanta, per esempio "titolare 95%"
    giocatori: int
    titolari: float  # quota di quelli partiti titolari davvero
    usata: float  # probabilità di partire titolare usata adesso nel modello


def _stato_e_p(chiave: str) -> tuple[str, float | None]:
    stato, _, p = chiave.rpartition(" ")
    if stato and p.endswith("%") and p[:-1].isdigit():
        return stato, int(p[:-1]) / 100
    return chiave, None


def riepilogo(aff: Affidabilita, predefinite: dict[str, float]) -> list[Riga]:
    """Le fasce con giocatori contati, dalla percentuale più alta. `predefinite`: probabilità usate per le fasce senza
    percentuale (per esempio "dubbio") quando non ci sono dati."""
    righe = []
    for chiave, c in aff.fasce.items():
        if c.giocatori == 0:
            continue
        stato, p = _stato_e_p(chiave)
        base = p if p is not None else predefinite.get(stato, 0.0)
        righe.append(((p is None, -(p or 0.0), stato), Riga(chiave, c.giocatori, c.titolari / c.giocatori, aff.p_titolare(stato, p, base))))
    return [r for _, r in sorted(righe, key=lambda x: x[0])]


@dataclass
class RigaFotmob:
    stato: str  # cosa diceva FotMob, per esempio "fuori dalla probabile"
    giocatori: int
    sos: float  # probabilità media che dava SOS Fanta (corretta con l'affidabilità) a questi giocatori
    titolari: float  # quota di quelli partiti titolari davvero


def riepilogo_fotmob(aff: Affidabilita, predefinite: dict[str, float]) -> list[RigaFotmob]:
    """I conteggi degli incroci raggruppati per stato FotMob: quando FotMob diceva così, quanto stimava SOS Fanta e
    quanti sono partiti titolari davvero."""
    per_stato: dict[str, list[float]] = {}
    for chiave, c in aff.incroci.items():
        if c.giocatori == 0:
            continue
        f_sos, _, stato_fotmob = chiave.partition(" · FotMob ")
        stato, p = _stato_e_p(f_sos)
        base = p if p is not None else predefinite.get(stato, 0.0)
        t = per_stato.setdefault(stato_fotmob, [0, 0.0, 0])
        t[0] += c.giocatori
        t[1] += aff.p_titolare(stato, p, base) * c.giocatori
        t[2] += c.titolari
    righe = [RigaFotmob(k, int(n), sos / n, tit / n) for k, (n, sos, tit) in per_stato.items()]
    return sorted(righe, key=lambda r: -r.sos)


def registra_probabili(
    aff: Affidabilita, chiave: str, probabili: Probabili, fotmob: dict[tuple[str, str], str] | None = None
) -> None:
    """Salva le probabili su cui si basa il consiglio della giornata `chiave` (si sostituiscono a ogni giro), con lo
    stato FotMob di ogni giocatore (`fotmob`, per (squadra, nome) di SOS Fanta; "" se FotMob non dice niente)."""
    precedenti = aff.in_attesa.get(chiave, {})
    fotmob = fotmob or {}
    aff.in_attesa[chiave] = {
        "giocatori": [[x.squadra, x.nome, x.stato, x.p_titolare, fotmob.get((x.squadra, x.nome), "")]
                      for x in probabili.giocatori],
        "contate": precedenti.get("contate", []),
    }
    for vecchia in sorted(aff.in_attesa)[:-MAX_IN_ATTESA]:
        del aff.in_attesa[vecchia]


def conta(aff: Affidabilita, chiave: str, voti: dict[tuple[str, str], PartitaVoti]) -> int:
    """Confronta le probabili salvate per la giornata `chiave` con i voti ufficiali delle partite non ancora contate.
    Restituisce quanti giocatori ha contato."""
    attesa = aff.in_attesa.get(chiave)
    if not attesa:
        return 0
    contate = {tuple(c) for c in attesa["contate"]}
    contati = 0
    for incontro, pv in voti.items():
        if incontro in contate:
            continue
        squadre = {}
        for squadra in (pv.casa, pv.trasferta):
            k = chiave_squadra(squadra)
            giocatori = [g for g in pv.giocatori if chiave_squadra(g.squadra) == k]
            if sum(g.titolare for g in giocatori) < TITOLARI_MINIMI:
                break  # voti incompleti: la partita si conta a un giro successivo
            squadre[k] = giocatori
        else:
            for riga in attesa["giocatori"]:
                squadra, nome, stato, p = riga[:4]
                stato_fotmob = riga[4] if len(riga) > 4 else ""
                giocatori = squadre.get(chiave_squadra(squadra))
                if giocatori is None:
                    continue
                trovato = abbina(nome, [g.nome for g in giocatori]).indice
                g = giocatori[trovato] if trovato is not None else None  # non c'è nei voti: non ha giocato
                conteggi = [aff.fasce.setdefault(fascia(stato, p), Conteggio())]
                if stato_fotmob:
                    conteggi.append(aff.incroci.setdefault(incrocio(fascia(stato, p), stato_fotmob), Conteggio()))
                for c in conteggi:
                    c.giocatori += 1
                    c.titolari += bool(g and g.titolare)
                    c.entrati += bool(g and not g.titolare and g.voto is not None)
                contati += 1
            attesa["contate"].append(list(incontro))
            if chiave not in aff.giornate:
                aff.giornate.append(chiave)
    return contati


def chiudi(aff: Affidabilita, chiave: str) -> None:
    """La giornata è chiusa: le sue probabili non servono più."""
    aff.in_attesa.pop(chiave, None)


def carica(file: Path = FILE, file_probabili: Path = FILE_PROBABILI) -> Affidabilita:
    aff = Affidabilita()
    try:
        dati = json.loads(Path(file).read_text(encoding="utf-8"))
        if dati.get("versione") == VERSIONE:
            aff.fasce = {k: Conteggio(**v) for k, v in dati.get("fasce", {}).items()}
            aff.incroci = {k: Conteggio(**v) for k, v in dati.get("incroci", {}).items()}
            aff.giornate = list(dati.get("giornate", []))
    except (OSError, ValueError, TypeError, AttributeError):
        aff = Affidabilita()
    try:
        attesa = json.loads(Path(file_probabili).read_text(encoding="utf-8"))
        if isinstance(attesa, dict):
            aff.in_attesa = attesa
    except (OSError, ValueError):
        pass
    return aff


def salva(aff: Affidabilita, file: Path = FILE, file_probabili: Path = FILE_PROBABILI) -> None:
    Path(file).parent.mkdir(parents=True, exist_ok=True)
    dati = {
        "versione": VERSIONE,
        "fasce": {k: asdict(c) for k, c in sorted(aff.fasce.items())},
        "incroci": {k: asdict(c) for k, c in sorted(aff.incroci.items())},
        "giornate": aff.giornate,
    }
    Path(file).write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
    Path(file_probabili).write_text(json.dumps(aff.in_attesa, ensure_ascii=False), encoding="utf-8")
