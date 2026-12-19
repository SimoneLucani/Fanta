"""Analisi tattica delle partite: i gol attesi di ogni squadra ricavati dai numeri delle partite giocate.

Ogni squadra è descritta da quello che crea e da quello che concede, fase per fase (azione manovrata,
contropiede, palla inattiva, rigori), più gol, grandi occasioni, tiri e tocchi in area, possesso, pressing,
campo occupato e duelli aerei. I numeri vengono dalle partite di FotMob (fanta/fonti/partite.py):
- quelle della stagione in corso, con più peso alle più recenti;
- la stagione precedente come punto di partenza, che conta come qualche partita (per le neopromosse,
  i numeri tipici delle neopromosse degli anni passati).
Il livello gol del campionato si corregge con i gol veri della stagione: il modello rifà le previsioni delle partite
già giocate e, se ha previsto meno gol di quelli segnati, alza tutti i gol attesi in proporzione (`fiducia_livello`).

I gol attesi di una squadra in una partita vengono da un modello di Poisson che incrocia l'attacco di una
squadra con la difesa dell'altra. Quali numeri usare e con che peso è stato deciso sulle stagioni passate
(strumenti/tattica.py, coefficienti in fanta/tattica.json), tenendo da parte le stagioni di verifica.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FILE = Path(__file__).with_name("tattica.json")

# Fasi di gioco dei tiri (situazione FotMob).
AZIONE = {"RegularPlay", "IndividualPlay"}
CONTROPIEDE = {"FastBreak"}
PIAZZATI = {"FromCorner", "SetPiece", "FreeKick", "ThrowInSetPiece"}
XG_RIGORE = 0.79  # xG di un rigore su FotMob

# Grandezze tenute per ogni squadra in ogni partita: nome -> chiave FotMob (None = calcolata dai tiri).
CHIAVI = {
    "gol": None, "xg": "expected_goals", "npxg": None, "xg_azione": None, "xg_contropiede": None,
    "xg_piazzati": None, "rigori": None, "tiri": "total_shots", "tiri_area": "shots_inside_box",
    "tiri_porta": "ShotsOnTarget", "grandi_occasioni": "big_chance", "tocchi_area": "touches_opp_box",
    "possesso": "BallPossesion", "passaggi": "passes", "passaggi_precisi": "accurate_passes",
    "passaggi_meta_avv": "opposition_half_passes", "passaggi_propria_meta": "own_half_passes",
    "cross": "accurate_crosses", "lanci": "long_balls_accurate", "angoli": "corners", "aerei": "aerials_won",
    "duelli": "duel_won", "contrasti": "matchstats.headers.tackles", "intercetti": "interceptions",
    "falli": "fouls", "respinte": "clearances", "parate": "keeper_saves", "rossi": "red_cards",
    "dribbling": "dribbles_succeeded",
}
GRANDEZZE = tuple(CHIAVI)


def numeri(riassunto: dict, lato: int) -> dict[str, float]:
    """Le grandezze di una squadra (0 = casa, 1 = trasferta) in una partita; NaN se FotMob non le dà."""
    squadra = riassunto["squadre"][lato]
    dati = squadra.get("numeri") or {}
    r = {g: float(dati[k]) if k is not None and k in dati else math.nan for g, k in CHIAVI.items()}
    r["gol"] = float(squadra["gol"]) if squadra.get("gol") is not None else math.nan
    tiri = [t for t in riassunto.get("tiri") or [] if t.get("squadra") == lato and not t.get("autogol")]

    def xg(situazioni: set[str]) -> float:
        return sum(float(t.get("xg") or 0.0) for t in tiri if t.get("situazione") in situazioni)

    r["xg_azione"], r["xg_contropiede"], r["xg_piazzati"] = xg(AZIONE), xg(CONTROPIEDE), xg(PIAZZATI)
    r["rigori"] = float(sum(1 for t in tiri if t.get("situazione") == "Penalty"))
    if math.isnan(r["xg"]):
        r["xg"] = sum(float(t.get("xg") or 0.0) for t in tiri)
    r["npxg"] = float(dati.get("expected_goals_non_penalty", r["xg"] - XG_RIGORE * r["rigori"]))
    return r


# --- Parametri ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Parametri:
    emivita: float = 10.0  # dopo quante partite una partita pesa la metà
    peso_prior: float = 8.0  # quante partite vale la stagione precedente
    ritorno: float = 0.85  # quanto della distanza dalla media della stagione precedente si conserva
    peso_prior_lega: float = 60.0  # squadre-partita che vale la media gol della stagione precedente
    # Gol "di fiducia" nel livello previsto: correzione = (gol veri + f) / (gol previsti + f) sulle partite della stagione
    # già giocate. 0 = nessuna correzione.
    fiducia_livello: float = 0.0
    fattore_neo: dict[str, dict[str, float]] = field(default_factory=dict)  # "fatti"/"subiti" -> grandezza -> rapporto
    intercetta: float = 0.0
    coefficienti: dict[str, float] = field(default_factory=dict)  # caratteristica -> coefficiente
    rho: float = 0.0  # correzione di Dixon e Coles per i risultati con pochi gol
    verifica: dict = field(default_factory=dict)
    stagioni: tuple[str, ...] = ()
    partite: int = 0

    @property
    def descrizione(self) -> str:
        if not self.stagioni:
            return ""
        return f"{self.partite:,} partite di Serie A delle stagioni {self.stagioni[0]} → {self.stagioni[-1]}".replace(",", ".")


def carica(percorso: Path = FILE) -> Parametri | None:
    if not percorso.exists():
        return None
    d = json.loads(percorso.read_text(encoding="utf-8"))
    s = d["stime"]
    m = d["modello"]
    return Parametri(
        emivita=float(s["emivita"]), peso_prior=float(s["peso_prior"]), ritorno=float(s["ritorno"]),
        peso_prior_lega=float(s["peso_prior_lega"]), fiducia_livello=float(s.get("fiducia_livello", 0.0)),
        fattore_neo=s["fattore_neo"],
        intercetta=float(m["intercetta"]), coefficienti={k: float(v) for k, v in m["coefficienti"].items()},
        rho=float(m.get("rho", 0.0)), verifica=d.get("verifica", {}), stagioni=tuple(d["dati"]["stagioni"]),
        partite=int(d["dati"]["partite"]),
    )


# --- Stime delle squadre ------------------------------------------------------------------------------------------


@dataclass
class StimaSquadra:
    """Quello che una squadra crea (fatti) e concede (subiti) a partita, prima della prossima partita."""

    nome: str
    partite: int  # nella stagione in corso
    neopromossa: bool
    fatti: dict[str, float]
    subiti: dict[str, float]

    def stile(self) -> dict[str, float]:
        f, s = self.fatti, self.subiti
        difesa = f["contrasti"] + f["intercetti"] + f["falli"]
        return dict(
            possesso=f["possesso"],
            # passaggi lasciati fare all'avversario nella sua metà campo per ogni azione difensiva (più basso = più pressing)
            ppda=s["passaggi_propria_meta"] / max(difesa, 1e-6),
            # quota dei passaggi nella metà campo avversaria fatti dalla squadra (campo occupato)
            campo=f["passaggi_meta_avv"] / max(f["passaggi_meta_avv"] + s["passaggi_meta_avv"], 1e-6),
            aerei=f["aerei"] / max(f["aerei"] + s["aerei"], 1e-6),
            lanci=f["lanci"] / max(f["passaggi_precisi"], 1e-6),
        )


def _media_partite(partite: list[dict]) -> tuple[dict[str, float], dict[str, dict[str, list[float]]]]:
    """Media di lega di ogni grandezza e, per squadra, i valori fatti/subiti."""
    tutte: dict[str, list[float]] = {g: [] for g in GRANDEZZE}
    per_squadra: dict[str, dict[str, list[float]]] = {}
    for p in partite:
        for lato in (0, 1):
            a, b = numeri(p, lato), numeri(p, 1 - lato)
            nome = p["squadre"][lato]["nome"]
            d = per_squadra.setdefault(nome, {"fatti": [], "subiti": []})
            d["fatti"].append(a)
            d["subiti"].append(b)
            for g in GRANDEZZE:
                if not math.isnan(a[g]):
                    tutte[g].append(a[g])
    return {g: float(np.mean(v)) if v else math.nan for g, v in tutte.items()}, per_squadra


def _media(valori: list[dict[str, float]], g: str) -> float:
    v = [x[g] for x in valori if not math.isnan(x[g])]
    return float(np.mean(v)) if v else math.nan


class Stimatore:
    """Segue una stagione partita per partita e dà, in ogni momento, le stime di ogni squadra.

    Ogni grandezza si misura rispetto alla media di lega della stagione in corso (che parte da quella della
    stagione precedente e la lascia man mano che si gioca): il numero di gol, tiri e occasioni cambia molto da
    una stagione all'altra, e le squadre vanno confrontate con il campionato che stanno giocando.
    Le partite della stagione pesano di più se recenti (dimezzano ogni `emivita` partite della squadra); la
    stagione precedente conta come `peso_prior` partite, con i numeri della squadra rispetto alla media di allora.
    """

    def __init__(self, precedente: list[dict], par: Parametri, chiave=lambda nome: nome):
        self.par = par
        self.chiave = chiave
        self.precedente, per_squadra = _media_partite(precedente)
        # Numeri della stagione precedente di ogni squadra, rispetto alla media di lega di allora.
        self.prior: dict[str, tuple[dict[str, float], dict[str, float]]] = {}
        for nome, d in per_squadra.items():
            self.prior[chiave(nome)] = tuple(
                {
                    g: 1.0 + par.ritorno * (m / self.precedente[g] - 1.0) if not math.isnan(m) and self.precedente[g] > 0 else 1.0
                    for g in GRANDEZZE
                    for m in [_media(d[lato], g)]
                }
                for lato in ("fatti", "subiti")
            )
        self.calo = 0.5 ** (1 / par.emivita)
        self.somme: dict[str, dict[str, np.ndarray]] = {}  # chiave -> fatti/subiti -> [somma pesata, pesi] per grandezza
        self.partite: dict[str, int] = {}
        self.nomi: dict[str, str] = {}
        self.lega = np.zeros((2, len(GRANDEZZE)))  # somma e conteggio di ogni grandezza nella stagione finora

    @property
    def riferimento(self) -> dict[str, float]:
        """Media di lega della stagione in corso (per squadra e partita), partendo da quella della precedente."""
        p = self.par.peso_prior_lega
        return {
            g: (self.lega[0][i] + p * self.precedente[g]) / (self.lega[1][i] + p) if not math.isnan(self.precedente[g])
            else (self.lega[0][i] / self.lega[1][i] if self.lega[1][i] else math.nan)
            for i, g in enumerate(GRANDEZZE)
        }

    def livello(self) -> float:
        """Gol a partita di una squadra nella stagione in corso, partendo dalla media della precedente."""
        return self.riferimento["gol"]

    def _prior(self, k: str, rif: dict[str, float]) -> tuple[dict[str, float], dict[str, float], bool]:
        if k in self.prior:
            f, s = self.prior[k]
            return {g: rif[g] * f[g] for g in GRANDEZZE}, {g: rif[g] * s[g] for g in GRANDEZZE}, False
        neo = self.par.fattore_neo
        return (
            {g: rif[g] * neo.get("fatti", {}).get(g, 1.0) for g in GRANDEZZE},
            {g: rif[g] * neo.get("subiti", {}).get(g, 1.0) for g in GRANDEZZE},
            True,
        )

    def stima(self, nome: str, rif: dict[str, float] | None = None) -> StimaSquadra:
        k = self.chiave(nome)
        prior_f, prior_s, neo = self._prior(k, rif or self.riferimento)
        p = self.par.peso_prior
        stime = []
        for lato, prior in (("fatti", prior_f), ("subiti", prior_s)):
            s = self.somme.get(k, {}).get(lato)
            if s is None:
                stime.append(dict(prior))
            else:
                stime.append({g: (s[0][i] + p * prior[g]) / (s[1][i] + p) for i, g in enumerate(GRANDEZZE)})
        return StimaSquadra(self.nomi.get(k, nome), self.partite.get(k, 0), neo, stime[0], stime[1])

    def aggiungi(self, riassunto: dict) -> None:
        for lato in (0, 1):
            nome = riassunto["squadre"][lato]["nome"]
            k = self.chiave(nome)
            self.nomi[k] = nome
            self.partite[k] = self.partite.get(k, 0) + 1
            somme = self.somme.setdefault(k, {})
            for chi, valori in (("fatti", numeri(riassunto, lato)), ("subiti", numeri(riassunto, 1 - lato))):
                x = np.array([valori[g] for g in GRANDEZZE])
                s = somme.setdefault(chi, np.zeros((2, len(GRANDEZZE))))
                s *= self.calo
                presenti = ~np.isnan(x)
                s[0][presenti] += x[presenti]
                s[1][presenti] += 1.0
                if chi == "fatti":
                    self.lega[0][presenti] += x[presenti]
                    self.lega[1][presenti] += 1.0


# --- Caratteristiche della partita e gol attesi ----------------------------------------------------------------------

FASI = ("xg_azione", "xg_contropiede", "xg_piazzati")


def _rapporto(x: float, riferimento: float, minimo: float = 1e-3) -> float:
    """x rispetto alla media di lega; 1 (nella media) se la media manca o è zero (statistica non disponibile)."""
    if not riferimento > 0 or math.isnan(x):
        return 1.0
    return max(x, minimo) / riferimento


def media_lega(riferimento: dict[str, float]) -> StimaSquadra:
    """Una squadra nella media della lega: crea e concede quanto la media."""
    return StimaSquadra("media", 0, False, dict(riferimento), dict(riferimento))


def caratteristiche(T: StimaSquadra, O: StimaSquadra, casa: float, riferimento: dict[str, float], livello: float) -> dict[str, float]:
    """Le caratteristiche che il modello usa per i gol di T contro O (casa: 1 in casa, 0 fuori, 0,5 in campo neutro).

    a_x: quanto T fa di x rispetto alla media di lega (logaritmo del rapporto); d_x: quanto O concede di x.
    fasi_np: incrocio fase per fase (azione, contropiede, palla inattiva) di quanto T crea e O concede.
    """
    rif = riferimento
    c: dict[str, float] = {"casa": casa, "livello": math.log(livello)}
    for g in GRANDEZZE:
        c["a_" + g] = math.log(_rapporto(T.fatti[g], rif.get(g, math.nan)))
        c["d_" + g] = math.log(_rapporto(O.subiti[g], rif.get(g, math.nan)))
    # Stile delle due squadre: possesso, pressing (PPDA), campo occupato, duelli aerei, lanci lunghi.
    for lettera, s in (("T", T.stile()), ("O", O.stile())):
        c[f"s{lettera}_possesso"] = math.log(max(s["possesso"], 1e-3) / 50)
        c[f"s{lettera}_ppda"] = math.log(max(s["ppda"], 1e-3))
        c[f"s{lettera}_campo"] = math.log(max(2 * s["campo"], 1e-3))
        c[f"s{lettera}_aerei"] = math.log(max(2 * s["aerei"], 1e-3))
        c[f"s{lettera}_lanci"] = math.log(max(s["lanci"], 1e-3))
    fasi = ripartisci(T, O, rif, 1.0, grezzi=True)
    c["fasi_np"] = math.log(_rapporto(sum(fasi[f] for f in FASI), sum(rif[f] for f in FASI)))
    c["fasi_rig"] = math.log(_rapporto(fasi["rigori"] / XG_RIGORE, rif["rigori"]))
    return c


def gol_attesi(par: Parametri, caratt: dict[str, float]) -> float:
    return math.exp(par.intercetta + sum(coef * caratt[nome] for nome, coef in par.coefficienti.items()))


def correzione_livello(par: Parametri, previsti: float, veri: float) -> float:
    """Di quanto moltiplicare i gol attesi: gol veri contro gol previsti nelle partite della stagione già giocate.

    Il livello gol del campionato entra nel modello con un coefficiente stimato sulle stagioni passate (circa 0,5),
    quindi un campionato che segna molto più del solito (2026/27: 3,1 gol a partita contro 2,4) resta sottostimato.
    Provato sulle stagioni 2024/25, 2025/26 e 2026/27 (README, «La Serie A di quest'anno segna di più»)."""
    if par.fiducia_livello <= 0:
        return 1.0
    return (veri + par.fiducia_livello) / (previsti + par.fiducia_livello)


# --- Analisi delle partite della giornata ------------------------------------------------------------------------------

NOMI_FASI = {"xg_azione": "azione", "xg_contropiede": "contropiede", "xg_piazzati": "palla inattiva", "rigori": "rigori"}


@dataclass
class AnalisiPartita:
    casa: str
    trasferta: str
    stima_casa: StimaSquadra
    stima_trasferta: StimaSquadra
    gol_casa: float  # gol attesi secondo il modello tattico
    gol_trasferta: float
    base_casa: tuple[float, float]  # gol fatti e subiti contro una squadra media, in campo neutro
    base_trasferta: tuple[float, float]
    fasi_casa: dict[str, float]  # gol attesi per fase di gioco (la somma fa gol_casa)
    fasi_trasferta: dict[str, float]
    possesso_casa: float  # possesso palla atteso, in percentuale
    note: list[str] = field(default_factory=list)


@dataclass
class AnalisiGiornata:
    partite: list[AnalisiPartita]
    squadre: dict[str, StimaSquadra]  # tutte le squadre del campionato, per chiave
    classifiche: dict[str, dict[str, int]]  # indicatore -> chiave squadra -> posizione (1 = il valore più alto)
    riferimento: dict[str, float]
    livello: float
    stagione: str
    partite_stagione: int  # partite della stagione in corso già giocate
    partite_precedente: int
    avvisi: list[str] = field(default_factory=list)
    giornata: int | None = None  # numero della giornata di Serie A, dal calendario di FotMob
    # Numeri di ogni giocatore nella stagione precedente (per id FotMob): minuti, gol, xG, assist, xA.
    giocatori_precedente: dict[int, dict[str, float]] = field(default_factory=dict)
    # Correzione del livello gol con i gol veri della stagione, e gol previsti/veri delle partite già giocate.
    correzione_livello: float = 1.0
    gol_stagione: tuple[float, float] = (0.0, 0.0)

    def trova(self, casa: str, trasferta: str, chiave=lambda n: n) -> AnalisiPartita | None:
        for a in self.partite:
            if chiave(a.casa) == chiave(casa) and chiave(a.trasferta) == chiave(trasferta):
                return a
        return None


def ripartisci(T: StimaSquadra, O: StimaSquadra, riferimento: dict[str, float], gol: float,
               grezzi: bool = False) -> dict[str, float]:
    """Divide i gol attesi tra le fasi di gioco: per ogni fase, quanto T crea per quanto O concede.

    Con grezzi=True dà gli xG attesi di ogni fase (quanto T crea per quanto O concede, diviso la media di lega).
    """
    rif = riferimento
    xg = {f: rif[f] * _rapporto(T.fatti[f], rif[f], 0.0) * _rapporto(O.subiti[f], rif[f], 0.0) for f in (*FASI, "rigori")}
    xg = {f: 0.0 if math.isnan(v) else v for f, v in xg.items()}
    xg["rigori"] *= XG_RIGORE
    if grezzi:
        return xg
    totale = sum(xg.values())
    if totale <= 0:
        return {f: gol / len(xg) for f in xg}
    return {f: gol * v / totale for f, v in xg.items()}


# Indicatori per le classifiche: nome -> (funzione della stima, True se il valore alto è "di più").
def _indicatori(s: StimaSquadra) -> dict[str, float]:
    stile = s.stile()
    return {
        "gol_fatti": s.fatti["gol"], "gol_subiti": s.subiti["gol"], "xg_fatti": s.fatti["npxg"], "xg_subiti": s.subiti["npxg"],
        **{f"{f}_fatti": s.fatti[f] for f in (*FASI, "rigori")},
        **{f"{f}_subiti": s.subiti[f] for f in (*FASI, "rigori")},
        "grandi_occasioni_fatte": s.fatti["grandi_occasioni"], "grandi_occasioni_concesse": s.subiti["grandi_occasioni"],
        "possesso": stile["possesso"], "pressing": -stile["ppda"], "campo": stile["campo"], "aerei": stile["aerei"],
        "cross": s.fatti["cross"], "lanci": stile["lanci"],
    }


def _classifiche(squadre: dict[str, StimaSquadra]) -> dict[str, dict[str, int]]:
    valori = {k: _indicatori(s) for k, s in squadre.items()}
    nomi = next(iter(valori.values())).keys() if valori else []
    return {n: {k: i + 1 for i, k in enumerate(sorted(valori, key=lambda k: -valori[k][n]))} for n in nomi}


def _posto(n: int) -> str:
    return f"{n}ª"


def _davanti(posto: int) -> str:
    """'solo 3 squadre ne concedono di più' per chi è 4ª tra quelle che concedono di più."""
    if posto <= 1:
        return "nessuna squadra ne concede di più"
    return "solo 1 squadra ne concede di più" if posto == 2 else f"solo {posto - 1} squadre ne concedono di più"


def _note(a: AnalisiPartita, classifiche: dict[str, dict[str, int]], chiave, rif: dict[str, float]) -> list[str]:
    """Osservazioni tattiche sulla partita, scelte dove i numeri delle due squadre si incrociano di più."""
    candidate: list[tuple[float, str]] = []
    n = len(next(iter(classifiche.values()), {})) or 20
    for T, O, kt, ko in ((a.stima_casa, a.stima_trasferta, chiave(a.casa), chiave(a.trasferta)),
                         (a.stima_trasferta, a.stima_casa, chiave(a.trasferta), chiave(a.casa))):
        pos = lambda ind, k: classifiche.get(ind, {}).get(k, n)
        for f, testo in (("xg_piazzati", "da palla inattiva"), ("xg_contropiede", "in contropiede"), ("xg_azione", "su azione")):
            forza, debolezza = _rapporto(T.fatti[f], rif[f], 0.0), _rapporto(O.subiti[f], rif[f], 0.0)
            if forza >= 1.15 and debolezza >= 1.15:
                candidate.append((forza * debolezza,
                    f"{T.nome} crea {_xg(T.fatti[f])} xG a partita {testo} ({_posto(pos(f + '_fatti', kt))} in Serie A), "
                    f"{O.nome} ne concede {_xg(O.subiti[f])} ({_davanti(pos(f + '_subiti', ko))})."))
        rigori_t, rigori_o = _rapporto(T.fatti["rigori"], rif["rigori"], 0.0), _rapporto(O.subiti["rigori"], rif["rigori"], 0.0)
        if rigori_t >= 1.3 and rigori_o >= 1.3:
            candidate.append((rigori_t * rigori_o * 0.9,
                f"{T.nome} conquista molti rigori ({_xg(T.fatti['rigori'])} a partita) e {O.nome} ne concede tanti "
                f"({_xg(O.subiti['rigori'])})."))
        if pos("pressing", kt) <= 4 and pos("lanci", ko) >= n - 4:
            candidate.append((1.3,
                f"Il pressing di {T.nome} ({_posto(pos('pressing', kt))} in Serie A per intensità) contro una squadra che "
                f"costruisce palla a terra: {O.nome} è tra quelle che lanciano di meno."))
        if pos("cross", kt) <= 4 and pos("aerei", ko) >= n - 3:
            candidate.append((1.25,
                f"Tanti cross di {T.nome} ({_posto(pos('cross', kt))} in Serie A) contro una difesa che vince pochi "
                f"duelli aerei ({O.nome}, {_posto(pos('aerei', ko))})."))
    candidate.sort(key=lambda x: -x[0])
    return [t for _, t in candidate[:3]]


def _xg(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def numeri_giocatori(partite: list[dict]) -> dict[int, dict[str, float]]:
    """Minuti, gol, xG, assist e xA di ogni giocatore (per id FotMob) nelle partite date."""
    totali: dict[int, dict[str, float]] = {}
    for p in partite:
        for g in p.get("giocatori", []):
            if not g.get("minuti") or g.get("id") is None:
                continue
            t = totali.setdefault(g["id"], dict(minuti=0.0, gol=0.0, xg=0.0, assist=0.0, xa=0.0))
            n = g.get("numeri") or {}
            t["minuti"] += float(g["minuti"])
            for k, nome in (("gol", "goals"), ("xg", "expected_goals"), ("assist", "assists"), ("xa", "expected_assists")):
                t[k] += float(n.get(nome) or 0.0)
    return totali


def analizza(
    incontri: list[tuple[str, str]], correnti: list[dict], precedenti: list[dict], par: Parametri,
    squadre_stagione: list[str], stagione: str = "", chiave=lambda n: n,
) -> AnalisiGiornata:
    """Gol attesi e numeri tattici delle partite `incontri` [(casa, trasferta)], dopo le partite `correnti`.

    Una partita della giornata già giocata non entra nelle stime: la sua analisi resta quella di prima della partita.
    """
    st = Stimatore(precedenti, par, chiave=chiave)
    da_analizzare = {(chiave(c), chiave(t)) for c, t in incontri}
    correnti = [p for p in correnti
                if (chiave(p["squadre"][0]["nome"]), chiave(p["squadre"][1]["nome"])) not in da_analizzare]
    previsti = veri = 0.0
    for p in sorted(correnti, key=lambda p: p.get("inizio") or ""):
        if par.fiducia_livello > 0:  # la previsione che il modello avrebbe fatto prima della partita
            r = st.riferimento
            c, t = (st.stima(sq["nome"], r) for sq in p["squadre"])
            previsti += gol_attesi(par, caratteristiche(c, t, 1.0, r, r["gol"])) + gol_attesi(par, caratteristiche(t, c, 0.0, r, r["gol"]))
            veri += float(p["squadre"][0]["gol"]) + float(p["squadre"][1]["gol"])
        st.aggiungi(p)
    correzione = correzione_livello(par, previsti, veri)
    rif = st.riferimento
    liv = rif["gol"]
    media = media_lega(rif)
    squadre = {chiave(n): st.stima(n, rif) for n in squadre_stagione}
    classifiche = _classifiche(squadre)
    note_avvisi = []
    analisi = []
    for casa, trasferta in incontri:
        if chiave(casa) not in squadre or chiave(trasferta) not in squadre:
            note_avvisi.append(f"Analisi tattica: non trovo {casa if chiave(casa) not in squadre else trasferta} tra le squadre di FotMob.")
            continue
        T, O = squadre[chiave(casa)], squadre[chiave(trasferta)]
        gc = correzione * gol_attesi(par, caratteristiche(T, O, 1.0, rif, liv))
        gt = correzione * gol_attesi(par, caratteristiche(O, T, 0.0, rif, liv))
        base = lambda s: (correzione * gol_attesi(par, caratteristiche(s, media, 0.5, rif, liv)),
                          correzione * gol_attesi(par, caratteristiche(media, s, 0.5, rif, liv)))
        possesso = (T.fatti["possesso"] + 100 - O.fatti["possesso"]) / 2
        a = AnalisiPartita(casa, trasferta, T, O, gc, gt, base(T), base(O), ripartisci(T, O, rif, gc),
                           ripartisci(O, T, rif, gt), possesso)
        a.note = _note(a, classifiche, chiave, rif)
        analisi.append(a)
    return AnalisiGiornata(analisi, squadre, classifiche, rif, liv, stagione, len(correnti), len(precedenti), note_avvisi,
                           giocatori_precedente=numeri_giocatori(precedenti), correzione_livello=correzione,
                           gol_stagione=(previsti, veri))


PARAMETRI = carica()


def scarica_analisi(incontri: list[tuple[str, str]], usa_cache: bool = True) -> AnalisiGiornata | None:
    """Scarica (o prende dalla cache) le partite della stagione in corso e della precedente e analizza `incontri`."""
    from fanta.fonti.partite import calendario, partite_giocate, stagioni
    from fanta.nomi import chiave_squadra

    if PARAMETRI is None:
        return None
    elenco = stagioni(usa_cache)
    if len(elenco) < 2:
        raise RuntimeError("FotMob non elenca la stagione precedente")
    attuale = calendario(None, usa_cache)
    precedente = calendario(elenco[1], usa_cache)
    # Le partite finite non cambiano più: si prendono sempre dalla cache, anche quando si riscarica il resto.
    correnti = partite_giocate(attuale)
    precedenti = partite_giocate(precedente)
    if len(precedenti) < 300:  # senza la stagione precedente le stime di inizio stagione non hanno basi
        raise RuntimeError(f"FotMob ha dato solo {len(precedenti)} partite della stagione {elenco[1]}")
    nomi = sorted({i.casa for i in attuale} | {i.trasferta for i in attuale})
    analisi = analizza(incontri, correnti, precedenti, PARAMETRI, nomi, elenco[0], chiave_squadra)
    coppie = {(chiave_squadra(c), chiave_squadra(t)) for c, t in incontri}
    turni = Counter(i.giornata for i in attuale if i.giornata and (chiave_squadra(i.casa), chiave_squadra(i.trasferta)) in coppie)
    analisi.giornata = turni.most_common(1)[0][0] if turni else None
    finite = sum(1 for i in attuale if i.finita)
    if finite - len(correnti) > max(2, finite // 20):
        analisi.avvisi.append(
            f"Analisi tattica: FotMob non ha dato {finite - len(correnti)} delle {finite} partite giocate di questa "
            "stagione; le stime delle squadre usano le altre."
        )
    return analisi
