"""Probabili formazioni della prossima giornata da SOS Fanta."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from bs4 import BeautifulSoup

from fanta.rete import scarica

URL_PROBABILI = "https://www.sosfanta.com/lista-formazioni/probabili-formazioni-serie-a/"

TITOLARE = "titolare"
PANCHINA = "panchina"
DUBBIO = "dubbio"
INDISPONIBILE = "indisponibile"


@dataclass
class Partita:
    casa: str
    trasferta: str
    inizio: datetime | None
    modulo_casa: str = ""
    modulo_trasferta: str = ""

    def avversario(self, squadra: str) -> str:
        return self.trasferta if squadra == self.casa else self.casa

    def in_casa(self, squadra: str) -> bool:
        return squadra == self.casa


@dataclass
class GiocatoreProbabile:
    nome: str
    squadra: str
    stato: str  # TITOLARE, PANCHINA, DUBBIO o INDISPONIBILE
    p_titolare: float | None  # tra 0 e 1, se SOS Fanta la indica
    nota: str = ""


@dataclass
class Ballottaggio:
    squadra: str
    nomi: list[str]
    probabilita: list[float]  # tra 0 e 1, stessa lunghezza di `nomi`


@dataclass
class Probabili:
    partite: list[Partita] = field(default_factory=list)
    giocatori: list[GiocatoreProbabile] = field(default_factory=list)
    ballottaggi: list[Ballottaggio] = field(default_factory=list)


def _percentuale(testo: str) -> float | None:
    m = re.search(r"(\d+)\s*%", testo)
    return int(m.group(1)) / 100 if m else None


def _testo(nodo) -> str:
    return " ".join(nodo.get_text(" ", strip=True).split()) if nodo else ""


def _nome_giocatore(li) -> str:
    nodo = li.find("span", class_="truncate")
    return _testo(nodo)


def leggi_probabili(html: str) -> Probabili:
    zuppa = BeautifulSoup(html, "html.parser")
    risultato = Probabili()

    for articolo in zuppa.find_all("article", id=re.compile(r"^match-")):
        intestazione = articolo.find("header")
        squadre = [_testo(h) for h in intestazione.find_all("h2")]
        moduli = [_testo(s) for s in intestazione.find_all("span", class_="text-primary")]
        if len(squadre) != 2:
            continue
        orario = intestazione.find("time")
        inizio = None
        if orario and orario.get("datetime"):
            inizio = datetime.fromisoformat(orario["datetime"].replace("Z", "+00:00"))
        moduli += ["", ""]
        risultato.partite.append(Partita(squadre[0], squadre[1], inizio, moduli[0], moduli[1]))

        for sezione in articolo.find_all("section"):
            titolo = _testo(sezione.find("h3")).lower()
            colonne = sezione.find_all("ul", recursive=True)[:2]
            for squadra, colonna in zip(squadre, colonne):
                for li in colonna.find_all("li"):
                    if titolo == "ballottaggi":
                        nomi = [n.strip() for n in _nome_giocatore(li).split(" - ") if n.strip()]
                        probs = [_percentuale(_testo(s)) for s in li.find_all("span") if "%" in _testo(s)]
                        probs = [p for p in probs if p is not None]
                        if len(nomi) >= 2 and len(nomi) == len(probs):
                            risultato.ballottaggi.append(Ballottaggio(squadra, nomi, probs))
                        continue

                    nome = _nome_giocatore(li)
                    if not nome:
                        continue
                    if titolo == "titolari":
                        stato = TITOLARE
                    elif titolo == "panchina":
                        stato = PANCHINA
                    elif titolo == "in dubbio":
                        stato = DUBBIO
                    elif titolo in ("indisponibili", "squalificati"):
                        stato = INDISPONIBILE
                    else:
                        continue
                    badge = li.find("span", class_=re.compile(r"\bmin-w-9\b"))
                    p = _percentuale(_testo(badge)) if badge else None
                    nota_nodo = li.find("span", class_=re.compile(r"text-\[#7b809a\]"))
                    stato_icona = li.find("span", title=True)
                    nota = " ".join(x for x in [stato_icona["title"] if stato_icona else "", _testo(nota_nodo)] if x)
                    risultato.giocatori.append(GiocatoreProbabile(nome, squadra, stato, p, nota))

    return risultato


def scarica_probabili(usa_cache: bool = True) -> Probabili:
    html = scarica(URL_PROBABILI, durata_cache_s=1800, usa_cache=usa_cache).decode("utf-8", errors="replace")
    probabili = leggi_probabili(html)
    if not probabili.partite:
        raise RuntimeError(
            "Non ho trovato partite nella pagina delle probabili formazioni di SOS Fanta: "
            "forse il sito ha cambiato struttura."
        )
    return probabili
