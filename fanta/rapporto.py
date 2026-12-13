"""Il risultato della giornata in una forma unica, usata sia dal terminale sia dalla pagina web."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

from fanta.config import RUOLI, Regole
from fanta.fonti.sosfanta import Partita
from fanta.modello import ModelloGiornata
from fanta.ottimizzatore import Alternativa, Risultato
from fanta.simulazione import Mondo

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

    @property
    def partita(self) -> str:
        if not self.gioca:
            return "non gioca"
        return f"vs {self.avversario} ({'casa' if self.in_casa else 'fuori'})"


@dataclass
class Scelta:
    fuori: int
    dentro: int
    switch: list[tuple[int, int]]
    switch_cambia: bool
    differenza: float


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

    def g(self, i: int) -> Giocatore:
        return self.giocatori[i]

    def come_dizionario(self) -> dict:
        return asdict(self)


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
) -> Rapporto:
    adesso = adesso or datetime.now(timezone.utc)
    f, esito = risultato.formazione, risultato.esito
    valore = mondo.fantavoto.mean(axis=1)
    presenze = mondo.ha_voto.sum(axis=1)
    se_gioca = np.where(presenze > 0, mondo.fantavoto.sum(axis=1) / np.maximum(presenze, 1), 0.0)
    voto_se_gioca = np.where(presenze > 0, mondo.voto.sum(axis=1) / np.maximum(presenze, 1), 0.0)

    giocatori = []
    for i, x in enumerate(modello.giocatori):
        portiere = x.rosa.ruolo == "P"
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
