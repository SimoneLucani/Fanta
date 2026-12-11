"""Ricerca della formazione con il punteggio medio più alto.

Per ogni modulo ammesso:
1. si parte dagli 11 con il fantavoto atteso più alto;
2. si prova a scambiare ogni titolare con ogni riserva dello stesso ruolo, finché si migliora
   (serve perché il valore di un titolare dipende anche da chi ha dietro in panchina);
3. si cerca lo switch migliore e si ripete il punto 2.
La panchina è tutta la rosa restante, in ordine di fantavoto atteso quando prende voto.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fanta.config import RUOLI, Regole
from fanta.modello import ModelloGiornata
from fanta.punteggio import Esito, Formazione, calcola
from fanta.simulazione import Mondo

MAX_GIRI = 15


@dataclass
class Risultato:
    formazione: Formazione
    esito: Esito
    medie_per_modulo: dict[str, float]


class Ottimizzatore:
    def __init__(self, mondo: Mondo, modello: ModelloGiornata, regole: Regole):
        self.mondo, self.modello, self.regole = mondo, modello, regole
        self.per_ruolo = {r: [i for i, g in enumerate(modello.giocatori) if g.rosa.ruolo == r] for r in RUOLI}
        self.valore = mondo.fantavoto.mean(axis=1)  # fantavoto atteso, contando 0 se non gioca
        presenze = mondo.ha_voto.sum(axis=1)
        self.valore_se_gioca = np.where(presenze > 0, mondo.fantavoto.sum(axis=1) / np.maximum(presenze, 1), -1.0)
        self.p_voto = mondo.ha_voto.mean(axis=1)

    def media(self, f: Formazione) -> float:
        return float(calcola(self.mondo, f, self.regole).totale.mean())

    def _panchina(self, titolari: dict[str, list[int]]) -> dict[str, list[int]]:
        panchina = {}
        for r in RUOLI:
            riserve = [i for i in self.per_ruolo[r] if i not in titolari[r]]
            # Prima chi, quando prende voto, rende di più; chi non giocherà quasi mai va in fondo.
            riserve.sort(key=lambda i: (self.p_voto[i] > 0.01, self.valore_se_gioca[i]), reverse=True)
            panchina[r] = riserve
        return panchina

    def _ricerca_locale(self, f: Formazione) -> tuple[Formazione, float]:
        attuale = self.media(f)
        for _ in range(MAX_GIRI):
            migliore, migliore_media = None, attuale
            for r in RUOLI:
                for s in f.titolari[r]:
                    if s in f.switch:
                        continue
                    for c in self.per_ruolo[r]:
                        if c in f.titolari[r] or c in f.switch.values():
                            continue
                        nuova = f.copia()
                        nuova.titolari[r] = [c if x == s else x for x in nuova.titolari[r]]
                        nuova.panchina = self._panchina(nuova.titolari)
                        m = self.media(nuova)
                        if m > migliore_media + 1e-9:
                            migliore, migliore_media = nuova, m
            if migliore is None:
                break
            f, attuale = migliore, migliore_media
        return f, attuale

    def _candidati_switch(self, f: Formazione, r: str, s: int):
        """Formazioni con lo switch s -> b. La riserva b può essere già in panchina oppure un altro titolare
        (tipico dei ballottaggi): in quel caso b va in panchina e al suo posto entra una riserva."""
        usati = set(f.switch) | set(f.switch.values())
        for b in f.panchina[r]:
            if b not in usati:
                nuova = f.copia()
                nuova.switch[s] = b
                yield nuova
        for b in f.titolari[r]:
            if b == s or b in usati:
                continue
            for c in f.panchina[r]:
                if c in usati:
                    continue
                nuova = f.copia()
                nuova.titolari[r] = [c if x == b else x for x in nuova.titolari[r]]
                nuova.panchina = self._panchina(nuova.titolari)
                nuova.switch[s] = b
                yield nuova

    def _switch(self, f: Formazione, attuale: float) -> tuple[Formazione, float]:
        for _ in range(self.regole.switch_massimo):
            migliore, migliore_media = None, attuale
            for r in RUOLI:
                for s in f.titolari[r]:
                    if s in f.switch:
                        continue
                    for nuova in self._candidati_switch(f, r, s):
                        m = self.media(nuova)
                        if m > migliore_media + 1e-9:
                            migliore, migliore_media = nuova, m
            if migliore is None:
                break
            f, attuale = migliore, migliore_media
        return f, attuale

    def migliore(self) -> Risultato:
        risultati = {}
        for modulo in self.regole.moduli:
            servono = dict(zip(RUOLI, (1, *modulo)))
            if any(len(self.per_ruolo[r]) < servono[r] for r in RUOLI):
                continue
            titolari = {
                r: sorted(self.per_ruolo[r], key=lambda i: self.valore[i], reverse=True)[: servono[r]] for r in RUOLI
            }
            f = Formazione(modulo, titolari, self._panchina(titolari))
            f, m = self._ricerca_locale(f)
            if self.regole.switch_massimo > 0:
                f, m = self._switch(f, m)
                f, m = self._ricerca_locale(f)
            risultati["-".join(map(str, modulo))] = (f, m)

        if not risultati:
            raise ValueError("La rosa non ha abbastanza giocatori per nessuno dei moduli ammessi.")
        nome, (f, _) = max(risultati.items(), key=lambda x: x[1][1])
        return Risultato(f, calcola(self.mondo, f, self.regole), {k: v[1] for k, v in risultati.items()})
