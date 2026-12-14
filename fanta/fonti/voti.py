"""Voti ufficiali della giornata, dagli articoli "I voti di Casa-Trasferta al fanta" di SOS Fanta.

Sono i voti della redazione di Leghe Fantacalcio, quelli che contano nella lega. Ogni articolo riporta la sua
partita e, sotto "Gli altri voti", le altre partite della giornata già giocate. Per ogni partita:

    ✅ INTER-TORINO 3-3
    INTER - Martinez Jo. 5,5; Pavard 5,5 (78' Bonny 6), Stones 5, ...
    TORINO - Perri 6; ... Braganca 6 (75' Fitz-Jim sv (87' Fortini 5,5)), ...
    Gol: Adams C., Barella, Martinez L., Martinez L.
    Assist: Gineitis, Barella
    Ammoniti: Spence
    Espulsi: Comuzzo

Il primo della formazione è il portiere; tra parentesi chi è entrato dalla panchina, con il minuto; "sv" è senza
voto. Un nome ripetuto tra i gol vuol dire più gol.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from fanta.fonti.sosfanta import Partita
from fanta.nomi import abbina, chiave_squadra, normalizza
from fanta.rete import scarica

URL_VOTI = "https://www.sosfanta.com/voti-fantacalcio/"
SITO = "https://www.sosfanta.com"

# Righe degli eventi della partita -> campo di VotoGiocatore.
EVENTI = {
    "gol": "gol",
    "assist": "assist",
    "ammoniti": "ammonizioni",
    "espulsi": "espulsioni",
    "rigori parati": "rigori_parati",
    "rigori sbagliati": "rigori_sbagliati",
    "autogol": "autogol",
    "autoreti": "autogol",
}


@dataclass
class VotoGiocatore:
    nome: str  # come lo scrive Leghe Fantacalcio, ad esempio "Martinez Jo."
    squadra: str  # come nell'articolo, ad esempio "Inter"
    voto: float | None  # None: senza voto (sv)
    titolare: bool  # False se è entrato dalla panchina
    portiere: bool  # il primo della formazione
    gol_subiti: int  # gol della squadra avversaria: contano per il portiere
    gol: int = 0
    assist: int = 0
    ammonizioni: int = 0
    espulsioni: int = 0
    rigori_parati: int = 0
    rigori_sbagliati: int = 0
    autogol: int = 0


@dataclass
class PartitaVoti:
    casa: str
    trasferta: str
    gol_casa: int
    gol_trasferta: int
    giocatori: list[VotoGiocatore] = field(default_factory=list)


# Un giocatore nella formazione: "(46' " se è entrato dalla panchina, poi nome e voto ("6", "6,5", "sv").
_GIOCATORE = re.compile(r"(\(\s*(\d+)'\s*)?([^,;()]+?)\s+(\d{1,2}(?:[,.]\d{1,2})?|s\.?\s?v\.?)(?=[\s,;().]|$)", re.I)


def _voto(testo: str) -> float | None:
    if testo.lower().replace(".", "").replace(" ", "") == "sv":
        return None
    return float(testo.replace(",", "."))


def _squadre_titolo(testo: str, partite: list[Partita] | None) -> tuple[str, str] | None:
    """'NAPOLI-MILAN' -> ('Napoli', 'Milan'), usando i nomi delle partite della giornata se ci sono."""
    for p in partite or []:
        if normalizza(testo).replace(" ", "") == (normalizza(p.casa) + normalizza(p.trasferta)).replace(" ", ""):
            return p.casa, p.trasferta
        for i in (m.start() for m in re.finditer("-", testo)):
            if chiave_squadra(testo[:i]) == chiave_squadra(p.casa) and chiave_squadra(testo[i + 1:]) == chiave_squadra(p.trasferta):
                return p.casa, p.trasferta
    if testo.count("-") == 1:
        casa, trasferta = testo.split("-")
        return casa.strip().title(), trasferta.strip().title()
    return None


def leggi_voti(paragrafi: list[str], partite: list[Partita] | None = None) -> list[PartitaVoti]:
    """Le partite di un articolo, dai suoi paragrafi di testo (uno per riga)."""
    risultato: list[PartitaVoti] = []
    attuale: PartitaVoti | None = None
    eventi: dict[str, list[str]] = {}

    def chiudi():
        if attuale is None:
            return
        for campo, nomi in eventi.items():
            nomi_partita = [g.nome for g in attuale.giocatori]
            for nome in nomi:
                indice = next((i for i, n in enumerate(nomi_partita) if normalizza(n) == normalizza(nome)), None)
                if indice is None:
                    indice = abbina(nome, nomi_partita).indice
                if indice is not None:
                    g = attuale.giocatori[indice]
                    setattr(g, campo, getattr(g, campo) + 1)
        for g in attuale.giocatori:
            if g.espulsioni:  # il doppio giallo conta come espulsione, non anche come ammonizione
                g.ammonizioni = 0
        risultato.append(attuale)

    for riga in paragrafi:
        riga = re.sub(r"\s+", " ", riga).strip()
        intestazione = re.match(r"✅\s*(.+?)\s+(\d+)\s*-\s*(\d+)\s*$", riga)
        if intestazione:
            chiudi()
            squadre = _squadre_titolo(intestazione.group(1), partite)
            attuale, eventi = None, {}
            if squadre:
                attuale = PartitaVoti(squadre[0], squadre[1], int(intestazione.group(2)), int(intestazione.group(3)))
            continue
        if attuale is None:
            continue
        evento = re.match(r"([A-Za-zÀ-ÿ ]+?)\s*:\s*(.*)$", riga)
        if evento and evento.group(1).strip().lower() in EVENTI:
            nomi = [re.sub(r"\(.*?\)", "", n).strip() for n in evento.group(2).split(",")]
            eventi.setdefault(EVENTI[evento.group(1).strip().lower()], []).extend(n for n in nomi if n and n != "-")
            continue
        formazione = re.match(r"([A-ZÀ-Ü][A-ZÀ-Ü' .]*?)\s+-\s+(.+)$", riga)
        if not formazione:
            continue
        nome_squadra = formazione.group(1)
        if chiave_squadra(nome_squadra) == chiave_squadra(attuale.casa):
            squadra, subiti = attuale.casa, attuale.gol_trasferta
        elif chiave_squadra(nome_squadra) == chiave_squadra(attuale.trasferta):
            squadra, subiti = attuale.trasferta, attuale.gol_casa
        else:
            continue
        primo = True
        for m in _GIOCATORE.finditer(formazione.group(2)):
            nome = m.group(3).strip(" .;,")
            if not nome or nome.lower() == "sv":
                continue
            if m.group(3).strip().endswith("."):  # "Santos A." : il punto fa parte del nome
                nome = m.group(3).strip(" ;,")
            entrato = m.group(1) is not None
            attuale.giocatori.append(VotoGiocatore(
                nome=nome, squadra=squadra, voto=_voto(m.group(4)), titolare=not entrato,
                portiere=primo and not entrato, gol_subiti=subiti,
            ))
            primo = False
    chiudi()
    return risultato


def paragrafi_articolo(html: str) -> list[str]:
    zuppa = BeautifulSoup(html, "html.parser")
    return [re.sub(r"\s+", " ", p.get_text(" ", strip=True)) for p in zuppa.find_all("p")]


def data_articolo(html: str) -> datetime | None:
    m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', html)
    if not m:
        return None
    try:
        return datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
    except ValueError:
        return None


def articoli(html: str) -> list[tuple[str, str]]:
    """(indirizzo, titolo) degli articoli "I voti di ..." nell'elenco, dal più recente."""
    zuppa = BeautifulSoup(html, "html.parser")
    visti, risultato = set(), []
    for a in zuppa.find_all("a", href=True):
        titolo = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        if not titolo.lower().startswith("i voti di"):
            continue
        url = urljoin(SITO, a["href"])
        if url not in visti:
            visti.add(url)
            risultato.append((url, titolo))
    return risultato


def _della_partita(titolo: str, url: str, p: Partita) -> bool:
    m = re.match(r"i voti di (.+?)(?::| al fanta| la fanta|!|$)", titolo, re.I)
    if m and _squadre_titolo(m.group(1), [p]) == (p.casa, p.trasferta):
        return True
    slug = normalizza(url.replace("/", " ")).replace(" ", "-")
    return f"{normalizza(p.casa).replace(' ', '-')}-{normalizza(p.trasferta).replace(' ', '-')}" in slug


def scarica_voti(partite: list[Partita], usa_cache: bool = True) -> dict[tuple[str, str], PartitaVoti]:
    """I voti delle partite `partite` già pubblicati, per (chiave casa, chiave trasferta)."""
    elenco = articoli(scarica(URL_VOTI, durata_cache_s=1800, usa_cache=usa_cache).decode("utf-8", errors="replace"))
    inizio = min((p.inizio for p in partite if p.inizio), default=None)
    voti: dict[tuple[str, str], PartitaVoti] = {}
    chiavi = {(chiave_squadra(p.casa), chiave_squadra(p.trasferta)): p for p in partite}
    # Gli articoli della giornata, dal più recente: il primo di solito ha già tutte le partite giocate.
    da_leggere = [url for url, titolo in elenco if any(_della_partita(titolo, url, p) for p in partite)]
    for url in da_leggere:
        mancanti = [k for k in chiavi if k not in voti]
        if not mancanti:
            break
        html = scarica(url, durata_cache_s=6 * 3600, usa_cache=usa_cache).decode("utf-8", errors="replace")
        pubblicato = data_articolo(html)
        if inizio and pubblicato and pubblicato < inizio - timedelta(hours=12):
            continue  # un articolo di un'altra giornata con le stesse squadre
        for pv in leggi_voti(paragrafi_articolo(html), partite):
            k = (chiave_squadra(pv.casa), chiave_squadra(pv.trasferta))
            if k in chiavi and k not in voti and pv.giocatori:
                voti[k] = pv
    return voti


def come_dizionario(voti: dict[tuple[str, str], PartitaVoti]) -> list[dict]:
    """Per salvare i voti in un file JSON."""
    from dataclasses import asdict

    return [asdict(v) for v in voti.values()]


def da_dizionario(dati: list[dict]) -> dict[tuple[str, str], PartitaVoti]:
    voti = {}
    for d in dati:
        pv = PartitaVoti(d["casa"], d["trasferta"], d["gol_casa"], d["gol_trasferta"],
                         [VotoGiocatore(**g) for g in d["giocatori"]])
        voti[(chiave_squadra(pv.casa), chiave_squadra(pv.trasferta))] = pv
    return voti


if __name__ == "__main__":  # prova veloce: python -m fanta.fonti.voti
    from fanta.fonti.sosfanta import scarica_probabili

    trovati = scarica_voti(scarica_probabili().partite)
    print(json.dumps(come_dizionario(trovati), ensure_ascii=False, indent=1)[:3000])
