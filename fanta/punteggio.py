"""Calcolo del punteggio di una formazione con le regole della lega, su tutte le simulazioni insieme."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from fanta.config import RUOLI, Regole
from fanta.simulazione import Mondo


@dataclass
class Formazione:
    modulo: tuple[int, int, int]
    titolari: dict[str, list[int]]  # ruolo -> indici dei giocatori
    panchina: dict[str, list[int]]  # ruolo -> indici in ordine di ingresso
    switch: dict[int, int] = field(default_factory=dict)  # titolare -> riserva dello stesso ruolo

    def copia(self) -> "Formazione":
        return Formazione(
            self.modulo,
            {r: list(v) for r, v in self.titolari.items()},
            {r: list(v) for r, v in self.panchina.items()},
            dict(self.switch),
        )


@dataclass
class Esito:
    totale: np.ndarray  # punteggio in ogni simulazione
    modificatore: np.ndarray  # punti del modificatore difesa in ogni simulazione
    in_campo: np.ndarray  # quanti giocatori a voto (su 11) in ogni simulazione


def calcola(mondo: Mondo, f: Formazione, regole: Regole) -> Esito:
    n = mondo.n
    totale = np.zeros(n)
    in_campo = np.zeros(n, dtype=int)
    voti_ruolo: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}

    for r in RUOLI:
        # Il voto senza bonus serve solo al modificatore difesa (portiere e difensori).
        serve_voto = regole.modificatore_attivo and r in ("P", "D")
        disponibile = {b: mondo.ha_voto[b].copy() for b in f.panchina[r]}
        # Prima si applicano tutti gli switch del ruolo (la riserva di uno switch scattato non può entrare
        # al posto di un altro titolare), poi le sostituzioni.
        slot = []
        for s in f.titolari[r]:
            b = f.switch.get(s)
            if b is None:
                slot.append([mondo.ha_voto[s].copy(), mondo.fantavoto[s].copy(), mondo.voto[s].copy() if serve_voto else None])
                continue
            scatta = ~mondo.titolare[s]  # lo switch scatta se il titolare non parte titolare
            slot.append([
                np.where(scatta, mondo.ha_voto[b], mondo.ha_voto[s]),
                np.where(scatta, mondo.fantavoto[b], mondo.fantavoto[s]),
                np.where(scatta, mondo.voto[b], mondo.voto[s]) if serve_voto else None,
            ])
            if b in disponibile:
                disponibile[b] &= ~scatta

        # Sostituzioni ruolo per ruolo, in ordine di panchina, senza cambio modulo.
        for ha, fv, v in slot:
            manca = ~ha
            for b in f.panchina[r]:
                if not manca.any():
                    break
                entra = manca & disponibile[b]
                np.copyto(fv, mondo.fantavoto[b], where=entra)
                if serve_voto:
                    np.copyto(v, mondo.voto[b], where=entra)
                ha |= entra
                disponibile[b] &= ~entra
                manca &= ~entra
            totale += np.where(ha, fv, 0.0)
            in_campo += ha
        voti_ruolo[r] = [(ha, v) for ha, fv, v in slot]

    modificatore = np.zeros(n)
    if regole.modificatore_attivo and voti_ruolo["P"] and len(voti_ruolo["D"]) >= regole.modificatore_difensori_minimi:
        ha_p, voto_p = voti_ruolo["P"][0]
        difensori = np.array([np.where(ha, v, -np.inf) for ha, v in voti_ruolo["D"]])
        a_voto = np.isfinite(difensori).sum(axis=0)
        migliori3 = -np.sort(-difensori, axis=0)[:3]
        valido = ha_p & (a_voto >= regole.modificatore_difensori_minimi)
        media = np.where(valido, (voto_p + np.where(valido, migliori3.sum(axis=0), 0.0)) / 4, 0.0)
        assegnato = ~valido
        for soglia, punti in regole.modificatore_fasce:  # dalla fascia più alta
            prende = ~assegnato & (media >= soglia)
            modificatore = np.where(prende, punti, modificatore)
            assegnato |= prende
        totale = totale + modificatore

    return Esito(totale, modificatore, in_campo)
