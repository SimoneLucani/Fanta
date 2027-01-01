"""Il risultato della giornata in una forma unica, usata sia dal terminale sia dalla pagina web."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from fanta.config import RUOLI, Regole
from fanta.fonti.sosfanta import Partita
from fanta.modello import ModelloGiornata
from fanta.nomi import chiave_squadra
from fanta.ottimizzatore import Alternativa, Risultato
from fanta.resoconto import Resoconto, Voce
from fanta.simulazione import Mondo
from fanta.tattica import AnalisiGiornata, NOMI_FASI

try:
    from zoneinfo import ZoneInfo

    FUSO = ZoneInfo("Europe/Rome")
except Exception:  # su Windows senza il pacchetto tzdata
    FUSO = timezone(timedelta(hours=1))

GIORNI = ["lun", "mar", "mer", "gio", "ven", "sab", "dom"]
MAX_GOL_DISTRIBUZIONE = 4  # la distribuzione dei gol al fantacalcio si ferma a "4 o più"


def ora(d: datetime | None) -> str:
    if not d:
        return ""
    d = d.astimezone(FUSO)
    return f"{GIORNI[d.weekday()]} {d:%d/%m %H:%M}"


def giorno(d: datetime | None) -> str:
    if not d:
        return ""
    d = d.astimezone(FUSO)
    return f"{GIORNI[d.weekday()]} {d:%d/%m}"


@dataclass
class Giocatore:
    indice: int
    ruolo: str
    nome: str
    squadra: str
    avversario: str | None
    in_casa: bool
    inizio: str | None  # data e ora della partita, già nel fuso italiano ("sab 13/12 15:00")
    gioca: bool  # la sua squadra gioca questa giornata
    p_titolare: float
    p_voto: float
    fv_se_gioca: float
    fv_atteso: float
    voto_se_gioca: float
    p_gol: float | None
    p_assist: float | None
    p_porta_inviolata: float | None
    quota_gol: float | None
    quota_assist: float | None
    media_voto: float | None
    fanta_media: float | None
    partite_a_voto: int | None
    fonte_medie: str
    stato: str
    nome_sos: str | None
    nome_fotmob: str | None
    # Quando prende voto (per la scheda del giocatore sulla pagina).
    p_gol_se_gioca: float | None = None
    p_assist_se_gioca: float | None = None
    p_giallo_se_gioca: float | None = None
    p_rosso_se_gioca: float | None = None
    p_porta_inviolata_se_gioca: float | None = None
    fv_basso: float | None = None  # 8 volte su 10 il fantavoto, se gioca, sta tra fv_basso e fv_alto
    fv_alto: float | None = None
    minuti_da_titolare: float | None = None  # minuti previsti quando parte titolare
    fotmob: str = ""  # cosa dice FotMob: formazione ufficiale o probabile, indisponibile (con il rientro previsto)
    p_titolare_sos: float | None = None  # probabilità di partire titolare prima dell'incrocio con FotMob, se cambiata

    @property
    def partita(self) -> str:
        if not self.gioca:
            return "non gioca"
        return f"vs {self.avversario} ({'casa' if self.in_casa else 'fuori'})"


@dataclass
class SquadraPartita:
    nome: str
    gol_attesi: float  # quelli usati nella simulazione
    gol_modello: float | None  # dal modello tattico (o dalla formula semplice)
    gol_quote: float | None  # dalle quote dei bookmaker
    porta_inviolata: float  # probabilità di non subire gol
    fasi: dict[str, float]  # gol attesi per fase di gioco (azione, contropiede, palla inattiva, rigori)
    indicatori: dict[str, tuple[float, int]]  # nome -> (valore, posizione in Serie A: 1 = il migliore)
    miei: list[tuple[str, bool]]  # giocatori della rosa in questa squadra, e se sono tra gli 11 consigliati


@dataclass
class PartitaRapporto:
    casa: SquadraPartita
    trasferta: SquadraPartita
    inizio: str | None
    p_casa: float
    p_pareggio: float
    p_trasferta: float
    p_over: float  # più di 2,5 gol in tutto
    risultato: str  # il risultato esatto più probabile
    p_risultato: float
    risultati: list[tuple[str, float]]  # i RISULTATI_MOSTRATI risultati esatti più probabili, dal primo
    possesso_casa: float | None
    note: list[str]
    fonte: str


@dataclass
class Scelta:
    fuori: int
    dentro: int
    switch: list[tuple[int, int]]
    switch_cambia: bool
    differenza: float


@dataclass
class GiornataGiocata:
    """Una giornata dello storico: il consiglio dato prima della prima partita e com'è andata con i voti veri."""

    titolo: str  # "Giornata 15 · ven 11/12 → lun 14/12"
    breve: str  # "Giornata 15", o "Giornata del 11/12" se il numero non è noto
    consiglio_del: str  # quando è stato calcolato il consiglio, ad esempio "ven 11/12 17:17"
    modulo: str
    previsti: float  # punti attesi prima della giornata
    basso: float
    alto: float
    resoconto: Resoconto | None  # None finché non ci sono voti
    chiusa: bool  # il resoconto non cambia più


def giornate_giocate(voci: list[Voce], adesso: datetime) -> list[GiornataGiocata]:
    """Le giornate già iniziate dello storico, dalla più recente."""
    risultato = []
    for v in sorted(voci, key=lambda v: v.consiglio.chiave, reverse=True):
        c = v.consiglio
        if c.inizio() > adesso:
            continue
        primo, ultimo = giorno(c.inizio()), giorno(c.fine())
        periodo = primo if primo == ultimo else f"{primo} → {ultimo}"
        risultato.append(GiornataGiocata(
            titolo=(f"Giornata {c.giornata} · " if c.giornata else "Giornata ") + periodo,
            breve=f"Giornata {c.giornata}" if c.giornata else f"Giornata del {c.inizio().astimezone(FUSO):%d/%m}",
            consiglio_del=ora(datetime.fromisoformat(c.creato)), modulo=c.modulo,
            previsti=c.punteggio, basso=c.basso, alto=c.alto, resoconto=v.resoconto, chiusa=v.chiuso,
        ))
    return risultato


@dataclass
class VersionePrecedente:
    """Una formazione consigliata prima per questa giornata, confrontata con quella di adesso."""

    dal: str
    al: str
    differenze: list[str]  # cosa cambiare su Leghe per passare a quella di adesso
    perdita: float | None  # punti attesi in meno rispetto a quella di adesso (None se la rosa è cambiata)
    conviene: bool  # la differenza supera il margine di incertezza: conviene aggiornarla


@dataclass
class Rapporto:
    creato: str
    inizio_giornata: str | None
    fine_giornata: str | None
    giornata_iniziata: bool
    modulo: str
    punteggio: float
    punteggio_basso: float  # 8 volte su 10 il punteggio è tra basso e alto
    punteggio_alto: float
    modificatore_medio: float | None
    p_modificatore: float | None
    rischio_meno_di_11: float
    gol_fanta_attesi: float
    distribuzione_gol_fanta: list[float]  # probabilità di 0, 1, 2, 3, 4+ gol
    soglia_primo_gol: float
    punti_per_gol: float
    titolari: dict[str, list[int]]
    switch: list[tuple[int, int]]
    panchina: dict[str, list[int]]
    alternative: list[Scelta]
    moduli: list[tuple[str, float]]
    giocatori: list[Giocatore]
    avvisi: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)  # rosa usata, quote, crediti...
    partite: list[PartitaRapporto] = field(default_factory=list)  # analisi delle partite della giornata
    # Giornata iniziata con un consiglio salvato prima della prima partita: la formazione è quella, e non cambia più.
    bloccata: bool = False
    # Giornata iniziata senza un consiglio salvato prima: la formazione è ricalcolata a giornata in corso.
    ricalcolata: bool = False
    storico: list[GiornataGiocata] = field(default_factory=list)  # dalla più recente; con bloccata, la prima è questa
    # Quanto ci hanno preso le probabili di SOS Fanta nelle giornate giocate (fanta/affidabilita.py).
    affidabilita: list = field(default_factory=list)  # list[affidabilita.Riga]
    giornate_affidabilita: int = 0
    affidabilita_fotmob: list = field(default_factory=list)  # list[affidabilita.RigaFotmob]
    # Formazioni consigliate prima per questa giornata (dalla più recente) e da quando la formazione è questa.
    versioni: list[VersionePrecedente] = field(default_factory=list)
    invariato_dal: str | None = None
    # Orari esatti in UTC, per gli avvisi della pagina: quando è stato fatto il consiglio, quando inizia la giornata
    # e quando è previsto l'ultimo giro prima della giornata (solo con il workflow che lo fa partire).
    creato_iso: str | None = None
    inizio_iso: str | None = None
    ultimo_giro: str | None = None
    ultimo_giro_iso: str | None = None
    finestra_sveglia_ore: float = 120.0  # prima della giornata ogni giro punta la sveglia per il successivo

    def g(self, i: int) -> Giocatore:
        return self.giocatori[i]

    def come_dizionario(self) -> dict:
        return asdict(self)


def _poisson(lam: float, massimo: int = 10) -> np.ndarray:
    k = np.arange(massimo + 1)
    return np.exp(k * np.log(max(lam, 1e-9)) - lam - np.cumsum(np.log(np.maximum(k, 1))))


# Indicatori mostrati per ogni squadra: nome -> (classifica in tattica, True se la posizione va letta al contrario).
INDICATORI = {
    "xG creati": ("xg_fatti", False),
    "xG concessi": ("xg_subiti", True),  # 1ª = la difesa che concede meno
    "Possesso": ("possesso", False),
    "Pressing (PPDA)": ("pressing", False),  # 1ª = il pressing più intenso
    "Campo occupato": ("campo", False),
    "Duelli aerei vinti": ("aerei", False),
}


def _indicatori(analisi: AnalisiGiornata, nome: str) -> dict[str, tuple[float, int]]:
    k = chiave_squadra(nome)
    s = analisi.squadre.get(k)
    if s is None:
        return {}
    stile = s.stile()
    valori = {
        "xG creati": s.fatti["npxg"], "xG concessi": s.subiti["npxg"], "Possesso": stile["possesso"],
        "Pressing (PPDA)": stile["ppda"], "Campo occupato": 100 * stile["campo"], "Duelli aerei vinti": 100 * stile["aerei"],
    }
    n = len(analisi.squadre)
    risultato = {}
    for etichetta, (classifica, inversa) in INDICATORI.items():
        posto = analisi.classifiche.get(classifica, {}).get(k)
        if posto is not None:
            risultato[etichetta] = (float(valori[etichetta]), n + 1 - posto if inversa else posto)
    return risultato


RISULTATI_MOSTRATI = 3  # un solo risultato esatto dice poco: il più probabile ha di solito il 10-12%


def partite_giornata(
    modello: ModelloGiornata, partite: list[Partita], analisi: AnalisiGiornata | None, titolari: set[int]
) -> list[PartitaRapporto]:
    """Gol attesi, esiti, porta inviolata e numeri tattici di ogni partita della giornata."""
    risultato = []
    for p in partite:
        kc, kt = chiave_squadra(p.casa), chiave_squadra(p.trasferta)
        sc, st = modello.squadre.get(kc), modello.squadre.get(kt)
        if sc is None or st is None:
            continue
        a = analisi.trova(p.casa, p.trasferta, chiave_squadra) if analisi else None
        pc, pt = _poisson(sc.gol_attesi), _poisson(st.gol_attesi)
        m = np.outer(pc, pt)
        m /= m.sum()
        primi = [np.unravel_index(k, m.shape) for k in np.argsort(-m, axis=None, kind="stable")[:RISULTATI_MOSTRATI]]
        i, j = primi[0]
        tot = np.add.outer(np.arange(m.shape[0]), np.arange(m.shape[1]))

        def miei(chiave: str) -> list[tuple[str, bool]]:
            nomi = [(k not in titolari, x.rosa.nome) for k, x in enumerate(modello.giocatori)
                    if x.squadra_sos and chiave_squadra(x.squadra_sos) == chiave]
            return [(n, not fuori) for fuori, n in sorted(nomi)]

        def squadra(s, fasi: dict[str, float] | None, nome: str, subiti: float, chiave: str) -> SquadraPartita:
            totale = sum(fasi.values()) if fasi else 0.0
            return SquadraPartita(
                nome=nome, gol_attesi=float(s.gol_attesi), gol_modello=s.gol_attesi_modello, gol_quote=s.gol_attesi_quote,
                porta_inviolata=float(np.exp(-subiti)),
                fasi={NOMI_FASI[f]: float(s.gol_attesi * v / totale) for f, v in fasi.items()} if totale > 0 else {},
                indicatori=_indicatori(analisi, nome) if analisi else {}, miei=miei(chiave),
            )

        fonte = sc.fonte + (" e quote dei bookmaker" if sc.gol_attesi_quote is not None else "")
        risultato.append(PartitaRapporto(
            casa=squadra(sc, a.fasi_casa if a else None, p.casa, st.gol_attesi, kc),
            trasferta=squadra(st, a.fasi_trasferta if a else None, p.trasferta, sc.gol_attesi, kt),
            inizio=ora(p.inizio) if p.inizio else None,
            p_casa=float(np.tril(m, -1).sum()), p_pareggio=float(np.trace(m)), p_trasferta=float(np.triu(m, 1).sum()),
            p_over=float(m[tot > 2.5].sum()), risultato=f"{i}-{j}", p_risultato=float(m[i, j]),
            risultati=[(f"{a}-{b}", float(m[a, b])) for a, b in primi],
            possesso_casa=float(a.possesso_casa) if a else None, note=list(a.note) if a else [], fonte=fonte,
        ))
    return risultato


def crea(
    risultato: Risultato,
    modello: ModelloGiornata,
    mondo: Mondo,
    partite: list[Partita],
    regole: Regole,
    alternative: list[Alternativa],
    adesso: datetime | None = None,
    info: list[str] | None = None,
    avvisi: list[str] | None = None,
    analisi: AnalisiGiornata | None = None,
) -> Rapporto:
    adesso = adesso or datetime.now(timezone.utc)
    f, esito = risultato.formazione, risultato.esito
    valore = mondo.fantavoto.mean(axis=1)
    presenze = mondo.ha_voto.sum(axis=1)
    se_gioca = np.where(presenze > 0, mondo.fantavoto.sum(axis=1) / np.maximum(presenze, 1), 0.0)
    voto_se_gioca = np.where(presenze > 0, mondo.voto.sum(axis=1) / np.maximum(presenze, 1), 0.0)

    def se_gioca_p(evento, i: int) -> float | None:
        if evento is None or presenze[i] == 0:
            return None
        return float((evento[i] & mondo.ha_voto[i]).sum() / presenze[i])

    segna = None if mondo.gol is None else mondo.gol > 0
    serve = None if mondo.assist is None else mondo.assist > 0
    giocatori = []
    for i, x in enumerate(modello.giocatori):
        portiere = x.rosa.ruolo == "P"
        fv_gioca = mondo.fantavoto[i][mondo.ha_voto[i]]
        basso_g, alto_g = (np.percentile(fv_gioca, [10, 90]) if fv_gioca.size else (None, None))
        p = x.partita
        giocatori.append(
            Giocatore(
                indice=i,
                ruolo=x.rosa.ruolo,
                nome=x.rosa.nome,
                squadra=x.rosa.squadra,
                avversario=x.avversario if p else None,
                in_casa=bool(p and x.squadra_sos and p.in_casa(x.squadra_sos)),
                inizio=ora(p.inizio) if p and p.inizio else None,
                gioca=bool(p and x.squadra_sos),
                p_titolare=float(x.p_titolare),
                p_voto=float(mondo.ha_voto[i].mean()),
                fv_se_gioca=float(se_gioca[i]),
                fv_atteso=float(valore[i]),
                voto_se_gioca=float(voto_se_gioca[i]),
                p_gol=None if portiere else float((mondo.gol[i] > 0).mean()),
                p_assist=None if portiere else float((mondo.assist[i] > 0).mean()),
                p_porta_inviolata=float(mondo.porta_inviolata[i].mean()) if portiere else None,
                quota_gol=x.p_gol_quote,
                quota_assist=x.p_assist_quote,
                media_voto=x.rosa.media_voto,
                fanta_media=x.rosa.fanta_media,
                partite_a_voto=x.rosa.partite_a_voto,
                fonte_medie=x.fonte_medie,
                stato=x.stato_sos,
                nome_sos=x.nome_sos,
                nome_fotmob=x.nome_fotmob,
                p_gol_se_gioca=None if portiere else se_gioca_p(segna, i),
                p_assist_se_gioca=None if portiere else se_gioca_p(serve, i),
                p_giallo_se_gioca=se_gioca_p(mondo.giallo, i),
                p_rosso_se_gioca=se_gioca_p(mondo.rosso, i),
                p_porta_inviolata_se_gioca=se_gioca_p(mondo.porta_inviolata, i) if portiere else None,
                fv_basso=None if basso_g is None else float(basso_g),
                fv_alto=None if alto_g is None else float(alto_g),
                minuti_da_titolare=float(x.minuti_da_titolare),
                fotmob=x.stato_fotmob + (f" (rientro: {x.dettaglio_fotmob})" if x.dettaglio_fotmob else ""),
                p_titolare_sos=x.p_titolare_sos,
            )
        )

    inizi = [p.inizio for p in partite if p.inizio]
    gol_fanta = regole.gol_fanta(esito.totale)
    distribuzione = [float((gol_fanta == k).mean()) for k in range(MAX_GOL_DISTRIBUZIONE)]
    distribuzione.append(float((gol_fanta >= MAX_GOL_DISTRIBUZIONE).mean()))
    basso, alto = np.percentile(esito.totale, [10, 90])
    modificatore = esito.modificatore.any()

    return Rapporto(
        creato=ora(adesso),
        creato_iso=adesso.astimezone(timezone.utc).isoformat(),
        inizio_iso=min(inizi).astimezone(timezone.utc).isoformat() if inizi else None,
        inizio_giornata=ora(min(inizi)) if inizi else None,
        fine_giornata=ora(max(inizi)) if inizi else None,
        giornata_iniziata=bool(inizi and min(inizi) <= adesso),
        modulo="-".join(map(str, f.modulo)),
        punteggio=float(esito.totale.mean()),
        punteggio_basso=float(basso),
        punteggio_alto=float(alto),
        modificatore_medio=float(esito.modificatore.mean()) if modificatore else None,
        p_modificatore=float((esito.modificatore > 0).mean()) if modificatore else None,
        rischio_meno_di_11=float((esito.in_campo < 11).mean()),
        gol_fanta_attesi=float(gol_fanta.mean()),
        distribuzione_gol_fanta=distribuzione,
        soglia_primo_gol=regole.soglia_primo_gol,
        punti_per_gol=regole.punti_per_gol,
        titolari={r: sorted(f.titolari[r], key=lambda i: -valore[i]) for r in RUOLI},
        switch=list(f.switch.items()),
        panchina={r: list(f.panchina[r]) for r in RUOLI},
        alternative=[
            Scelta(a.fuori, a.dentro, list(a.switch.items()), a.switch != f.switch, a.differenza) for a in alternative
        ],
        moduli=sorted(risultato.medie_per_modulo.items(), key=lambda x: -x[1]),
        giocatori=giocatori,
        avvisi=list(avvisi or []) + modello.avvisi + [a for x in modello.giocatori for a in x.avvisi],
        info=list(info or []),
        partite=partite_giornata(modello, partite, analisi, {i for r in RUOLI for i in f.titolari[r]}),
    )


def testo_scelta(r: Rapporto, s) -> str:
    testo = f"{r.g(s.dentro).nome} al posto di {r.g(s.fuori).nome}"
    if s.switch_cambia:
        testo += (
            ", con switch " + ", ".join(f"{r.g(x).nome} ⇄ {r.g(y).nome}" for x, y in s.switch)
            if s.switch
            else ", senza switch"
        )
    return testo
