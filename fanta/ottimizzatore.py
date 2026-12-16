"""Ricerca della formazione con il punteggio medio più alto.

Per ogni modulo ammesso:
1. si parte dagli 11 con il fantavoto atteso più alto;
2. si prova a scambiare ogni titolare con ogni riserva dello stesso ruolo, finché si migliora
   (serve perché il valore di un titolare dipende anche da chi ha dietro in panchina);
3. si cerca lo switch migliore e si ripete il punto 2.
Sui moduli migliori si rifinisce poi la formazione: cambi di due titolari insieme, di nuovo lo switch
e l'ordine della panchina, provato sulla simulazione (conta anche per il modificatore difesa).
La panchina è tutta la rosa restante.

La ricerca usa le prime SIMULAZIONI_RICERCA giornate simulate; le scelte finali (il modulo tra i migliori, lo switch,
i cambi di un titolare, l'ordine della panchina e le alternative) si rifanno su tutte, che sono molte di più: la
precisione è quella di tutte le simulazioni, il tempo poco più di quello della ricerca.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations

import numpy as np

from fanta.config import RUOLI, Regole
from fanta.modello import ModelloGiornata
from fanta.punteggio import Esito, Formazione, calcola
from fanta.simulazione import Mondo

MAX_GIRI = 15
SOGLIA_EQUIVALENTE = 0.3  # punti: sotto questa differenza due scelte sono di fatto equivalenti
# Tra le alternative solo chi ha almeno questa probabilità di partire titolare: mettere titolare chi non
# gioca, con lo switch su chi gioca, "vale" uguale ma non è una scelta vera.
TITOLARE_MINIMO_ALTERNATIVA = 0.4
# Per lo stesso motivo, nella ricerca chi ha meno di quella probabilità va tra gli 11 (senza uno switch su di lui)
# solo se fa guadagnare almeno tanti punti: altrimenti si sceglie chi parte titolare. Il punteggio mostrato resta
# quello vero, senza questa correzione.
PENALITA_NON_TITOLARE = 0.15
INCERTO = 0.9  # i titolari sotto questa probabilità sono quelli su cui ha senso lo switch
MODULI_DA_RIFINIRE = 2  # quanti dei moduli migliori rifinire
DISTANZA_DA_RIFINIRE = 1.0  # punti: si rifinisce un modulo solo se è vicino al migliore
MIGLIORAMENTO_PANCHINA = 0.01  # punti: sotto questo guadagno l'ordine della panchina resta quello naturale
# Giornate simulate usate per la ricerca. Le prove sulla giornata 16 (6 semi per 10.000, 40.000, 100.000 e 200.000
# simulazioni) hanno scelto sempre gli stessi 11 titolari; cambiavano solo switch equivalenti (0,002 punti di
# differenza su un milione di giornate).
SIMULAZIONI_RICERCA = 50_000


@dataclass
class Alternativa:
    fuori: int  # titolare della formazione consigliata
    dentro: int  # chi entra al suo posto
    switch: dict[int, int]  # lo switch migliore con il cambio
    differenza: float  # punti attesi rispetto alla formazione consigliata (negativa)


@dataclass
class Risultato:
    formazione: Formazione
    esito: Esito
    medie_per_modulo: dict[str, float]


class Ottimizzatore:
    def __init__(self, mondo: Mondo, modello: ModelloGiornata, regole: Regole):
        self.mondo, self.modello, self.regole = mondo, modello, regole
        # Le simulazioni su cui si valutano le formazioni: durante la ricerca solo le prime, poi tutte.
        self.ricerca = mondo.prime(SIMULAZIONI_RICERCA) if mondo.n > SIMULAZIONI_RICERCA else mondo
        self.attivo = self.ricerca
        self.per_ruolo = {r: [i for i, g in enumerate(modello.giocatori) if g.rosa.ruolo == r] for r in RUOLI}
        self.valore = mondo.fantavoto.mean(axis=1)  # fantavoto atteso, contando 0 se non gioca
        presenze = mondo.ha_voto.sum(axis=1)
        self.valore_se_gioca = np.where(presenze > 0, mondo.fantavoto.sum(axis=1) / np.maximum(presenze, 1), -1.0)
        self.p_voto = mondo.ha_voto.mean(axis=1)

    def media(self, f: Formazione) -> float:
        return float(calcola(self.attivo, f, self.regole).totale.mean())

    def _obiettivo(self, f: Formazione) -> float:
        """Punteggio medio, meno la correzione per chi difficilmente parte titolare (vedi PENALITA_NON_TITOLARE)."""
        non_titolari = sum(
            1
            for r in RUOLI
            for s in f.titolari[r]
            if s not in f.switch and self.modello.giocatori[s].p_titolare < TITOLARE_MINIMO_ALTERNATIVA
        )
        return self.media(f) - PENALITA_NON_TITOLARE * non_titolari

    def _panchina(self, titolari: dict[str, list[int]]) -> dict[str, list[int]]:
        panchina = {}
        for r in RUOLI:
            riserve = [i for i in self.per_ruolo[r] if i not in titolari[r]]
            # Prima chi, quando prende voto, rende di più; chi non giocherà quasi mai va in fondo.
            riserve.sort(key=lambda i: (self.p_voto[i] > 0.01, self.valore_se_gioca[i]), reverse=True)
            panchina[r] = riserve
        return panchina

    def _ricerca_locale(self, f: Formazione) -> tuple[Formazione, float]:
        attuale = self._obiettivo(f)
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
                        m = self._obiettivo(nuova)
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
                        m = self._obiettivo(nuova)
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
        migliore_media = max(m for _, m in risultati.values())
        da_rifinire = sorted(risultati, key=lambda k: -risultati[k][1])[:MODULI_DA_RIFINIRE]
        for nome in da_rifinire:
            f, m = risultati[nome]
            if m >= migliore_media - DISTANZA_DA_RIFINIRE:
                risultati[nome] = self._rifinisci(f, m)

        # Verifica su tutte le simulazioni: si rivalutano i moduli e si rifanno le scelte fini dei migliori.
        self.attivo = self.mondo
        if self.ricerca is not self.mondo:
            risultati = {k: (f, self._obiettivo(f)) for k, (f, _) in risultati.items()}
            migliore_media = max(m for _, m in risultati.values())
            for nome in sorted(risultati, key=lambda k: -risultati[k][1])[:MODULI_DA_RIFINIRE]:
                f, m = risultati[nome]
                if m >= migliore_media - SOGLIA_EQUIVALENTE:
                    risultati[nome] = self._verifica(f, m)
        nome, (f, _) = max(risultati.items(), key=lambda x: x[1][1])
        medie = {k: self.media(v[0]) for k, v in risultati.items()}
        return Risultato(f, calcola(self.mondo, f, self.regole), medie)

    def _verifica(self, f: Formazione, attuale: float) -> tuple[Formazione, float]:
        """Rifà lo switch da capo, i cambi di un titolare e l'ordine della panchina (su tutte le simulazioni)."""
        if self.regole.switch_massimo > 0:
            senza = f.copia()
            senza.switch = {}
            g, m = self._switch(senza, self._obiettivo(senza))
            if m > attuale + 1e-9:
                f, attuale = g, m
        f, attuale = self._ricerca_locale(f)
        return self._ordina_panchina(f, attuale)

    def _scambi_doppi(self, f: Formazione, attuale: float) -> tuple[Formazione, float]:
        """Cambia due titolari insieme: trova miglioramenti che un cambio alla volta non vede (ad esempio
        due difensori della stessa squadra, legati dal modificatore)."""
        bloccati = set(f.switch) | set(f.switch.values())
        posti = [(r, s) for r in RUOLI for s in f.titolari[r] if s not in bloccati]
        riserve = {
            r: [c for c in self.per_ruolo[r] if c not in f.titolari[r] and c not in bloccati and self.p_voto[c] > 0.01]
            for r in RUOLI
        }
        migliore, migliore_media = f, attuale
        for (r1, s1), (r2, s2) in combinations(posti, 2):
            for c1 in riserve[r1]:
                for c2 in riserve[r2]:
                    if c1 == c2:
                        continue
                    nuova = f.copia()
                    nuova.titolari[r1] = [c1 if x == s1 else x for x in nuova.titolari[r1]]
                    nuova.titolari[r2] = [c2 if x == s2 else x for x in nuova.titolari[r2]]
                    nuova.panchina = self._panchina(nuova.titolari)
                    m = self._obiettivo(nuova)
                    if m > migliore_media + 1e-9:
                        migliore, migliore_media = nuova, m
        return migliore, migliore_media

    def _ordina_panchina(self, f: Formazione, attuale: float) -> tuple[Formazione, float]:
        """Prova a cambiare l'ordine di ingresso, ruolo per ruolo, finché il punteggio medio migliora."""
        for _ in range(MAX_GIRI):
            migliorata = False
            for r in RUOLI:
                panchina = f.panchina[r]
                for i in range(len(panchina)):
                    for j in range(i):
                        ordine = panchina[:j] + [panchina[i]] + panchina[j:i] + panchina[i + 1 :]
                        nuova = f.copia()
                        nuova.panchina[r] = ordine
                        m = self._obiettivo(nuova)
                        if m > attuale + MIGLIORAMENTO_PANCHINA:
                            f, attuale, migliorata = nuova, m, True
                            break
                    if migliorata:
                        break
            if not migliorata:
                break
        return f, attuale

    def _rifinisci(self, f: Formazione, attuale: float) -> tuple[Formazione, float]:
        for _ in range(MAX_GIRI):
            prima = attuale
            f, attuale = self._scambi_doppi(f, attuale)
            f, attuale = self._ricerca_locale(f)
            if self.regole.switch_massimo > 0:
                # Lo switch si rifà da capo: con titolari diversi può convenirne un altro.
                senza = f.copia()
                senza.switch = {}
                g, m = self._switch(senza, self._obiettivo(senza))
                if m > attuale + 1e-9:
                    f, attuale = g, m
            if attuale <= prima + 1e-9:
                break
        return self._ordina_panchina(f, attuale)

    def alternative(self, f: Formazione, soglia: float = SOGLIA_EQUIVALENTE) -> list[Alternativa]:
        """Cambi di un titolare, con lo stesso modulo, che costano meno di `soglia` punti.

        Per ogni cambio si prova nessuno switch, lo switch della formazione consigliata (se vale ancora) e
        ogni switch da un titolare incerto a una riserva del suo ruolo, compreso quello dal nuovo titolare
        a quello uscito (es. "gioca Rowe, se non parte gioca Cristante").
        """
        self.attivo = self.mondo  # le alternative si misurano su tutte le simulazioni
        base = self.media(f)
        trovate = []
        for r in RUOLI:
            for s in f.titolari[r]:
                for c in self.per_ruolo[r]:
                    if c in f.titolari[r] or self.modello.giocatori[c].p_titolare < TITOLARE_MINIMO_ALTERNATIVA:
                        continue
                    titolari = {k: list(v) for k, v in f.titolari.items()}
                    titolari[r] = [c if x == s else x for x in titolari[r]]
                    panchina = self._panchina(titolari)
                    possibili = [{}]
                    vecchio = {a: b for a, b in f.switch.items() if a != s and b != c}
                    if vecchio:
                        possibili.append(vecchio)
                    if self.regole.switch_massimo > 0:
                        for r2 in RUOLI:
                            for t in titolari[r2]:
                                if self.modello.giocatori[t].p_titolare < INCERTO:
                                    possibili += [{t: b} for b in panchina[r2] if self.p_voto[b] > 0.01]
                        possibili.append({c: s})
                    migliore = max(
                        ((self.media(Formazione(f.modulo, titolari, panchina, sw)), sw) for sw in possibili),
                        key=lambda x: x[0],
                    )
                    if base - migliore[0] < soglia:
                        trovate.append(Alternativa(s, c, migliore[1], migliore[0] - base))
        trovate.sort(key=lambda a: a.differenza, reverse=True)
        return trovate
