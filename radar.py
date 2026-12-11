#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Radar PS6 — controllo automatico delle notizie su PS6, sul caro chip e sui preordini,
e dall'11 dicembre 2026 anche su uscite tripla A, esclusive Sony, sconti del
PlayStation Store, giochi del mese PS Plus e catalogo Extra/Premium.

Gira su GitHub Actions. Non usa nessuna intelligenza artificiale, nessuna chiave a
pagamento e nessun account: solo feed RSS pubblici e qualche pagina sorvegliata.

Cosa fa, ogni volta che parte:
  1. legge quello che ha già visto (visti.json) e i dati della pagina (docs/dati.json);
  2. interroga le fonti;
  3. scarta i doppioni (stesso indirizzo oppure stesso titolo da un altro sito);
  4. decide tema, attendibilita e importanza con delle regole scritte qui sotto;
  5. aggiorna docs/dati.json, che e' quello che la pagina mostra;
  6. manda le notifiche sul telefono con ntfy.sh:
       SUBITO   PS6, giochi del mese PS Plus, grandi saldi del PS Store
       LA SERA  un solo messaggio con tutto il resto (uscite, esclusive, sconti
                singoli, catalogo Extra/Premium, caro chip)

Si cambia tutto da qui: le fonti stanno in FONTI e SENTINELLE, le parole che decidono
l'importanza stanno nel blocco PAROLE.
"""

import hashlib
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import feedparser
import requests

# ----------------------------------------------------------------------------
# Impostazioni generali
# ----------------------------------------------------------------------------

ROMA = ZoneInfo("Europe/Rome")
QUI = os.path.dirname(os.path.abspath(__file__))
FILE_DATI = os.path.join(QUI, "docs", "dati.json")
FILE_VISTI = os.path.join(QUI, "visti.json")

MAX_NOTIZIE = 400          # quante notizie tiene la pagina
MAX_VISTI = 8000           # quante chiavi ricorda, per non riproporre vecchie notizie
ATTESA = 20                # secondi di pazienza per ogni fonte
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

NTFY_SERVER = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
NTFY_TOPIC = (os.environ.get("NTFY_TOPIC") or "").strip()
REPO = (os.environ.get("GITHUB_REPOSITORY") or "").strip()

# ----------------------------------------------------------------------------
# Le parole che decidono. Cambiale senza paura: sono solo elenchi.
# ----------------------------------------------------------------------------

P_PS6 = ("ps6", "ps 6", "playstation 6", "playstation6")

# Sony, quando annuncera' la console, NON scrivera' «PS6»: scrivera' «the future of
# PlayStation», «the next PlayStation console», «la prossima generazione». Senza queste
# parole il radar si farebbe scappare l'annuncio piu' importante di tutti.
P_NUOVA = ("next playstation", "next-gen playstation", "next gen playstation",
           "next generation playstation", "next-generation playstation",
           "next playstation console", "next-generation console", "next gen console",
           "next generation console", "next-generation hardware", "next-gen hardware",
           "future of playstation", "futuro di playstation", "futuro della playstation",
           "prossima playstation", "nuova playstation", "prossima console sony",
           "prossima console", "nuova console sony", "nuova generazione di console",
           "prossima generazione di console", "console di prossima generazione")

# Solo i grandi appuntamenti: e' li' che si annuncia una console, non nei post sui giochi.
# NON «showcase» da solo: «God of War: il nuovo trailer showcases...» contiene
# «showcase», e cosi' un trailer era finito tra le notizie PS6 con importanza alta.
P_GRANDE_EVENTO = ("state of play", "playstation showcase")

# preordini: "aperti" fa scattare l'allarme rosso, "pronti" fa scattare il giallo
P_PRE_APERTI = ("preordini aperti", "preordini sono aperti", "preordine aperto", "preordinabile",
                "disponibile per il preordine", "preordina ora", "preordina adesso",
                "preorders are live", "preorders live", "pre-orders are live", "preorder now",
                "pre-order now", "preorders open", "pre-orders open", "preorders have opened",
                "ora in preordine", "aperti i preordini", "go live")
P_PRE_PRONTI = ("preordini apriranno", "apertura dei preordini", "data dei preordini",
                "quando aprono i preordini", "quando si preordina", "preorder date",
                "preorders start", "preorders begin", "preorders will open", "pre-order date",
                "avvisami", "notify me", "iscriviti per essere avvisato", "registrazione per il preordine",
                "preorder registration", "invito per il preordine", "queue")
P_PRE = P_PRE_APERTI + P_PRE_PRONTI + ("preordin", "pre-ordin", "preorder", "pre-order", "prenotazion")

P_CHIP = ("dram", "nand", "gddr", "hbm", "memorie", "memoria", "chip",
          "wafer", "foundry", "trendforce", "prezzi della memoria", "memory price",
          "memory prices", "caro chip", "costo delle memorie")
# «RAM» va cercata come parola intera. Prima era nella lista come " ram", con lo
# spazio davanti: ma contiene() toglie gli spazi dagli schemi, e «ram» trovava
# «framerate», «programma», «Instagram». Cosi' «GTA 6 crasha, come risolvere i
# problemi di framerate» era finito nel caro chip.
RE_RAM = re.compile(r"\bram\b")


def parla_di_chip(testo):
    return contiene(testo, P_CHIP) or bool(RE_RAM.search(piatto(testo)))

P_EVENTO = ("state of play", "playstation showcase", "showcase", "presentazione",
            "evento", "conferenza", "reveal", "annuncio")

P_UFFICIALE = ("sony annuncia", "annuncio ufficiale", "ufficialmente", "è ufficiale",
               "diventa ufficiale", "ora ufficiale", "sony conferma", "confermato da sony",
               "officially", "sony announces", "sony confirms", "official", "comunicato")

P_ANALISI = ("analisi", "analista", "analisti", "analyst", "forecast", "previsione",
             "previsioni", "stima", "stime", "trendforce", "counterpoint", "omdia",
             "idc", "report", "ricerca di mercato")

P_VOCE = ("rumor", "indiscrezion", "leak", "insider", "si dice", "secondo un",
          "sembra che", "reportedly", "allegedly", "voce di corridoio", "trapelat")

P_DATA_PREZZO = ("data di uscita", "data d'uscita", "release date", "prezzo", "price",
                 "costera", "quanto costa", "euro", "dollari", "lancio fissato")

P_RINVIO = ("rinvio", "rinviata", "rinviato", "slitta", "slittamento", "delay", "delayed",
            "postponed", "aumento di prezzo", "price increase", "piu' caro")

# ----------------------------------------------------------------------------
# Giochi, sconti e PS Plus (aggiunti l'11 dicembre 2026)
#
# ATTENZIONE: contiene() cerca pezzi di parola, quindi le parole corte sono
# pericolose. «esce» sta dentro «riesce», «persona» e' anche una persona vera,
# «may» in inglese e' ovunque. Per questo qui ci sono solo nomi e frasi lunghe.
# ----------------------------------------------------------------------------

MESI_IT = ("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
           "agosto", "settembre", "ottobre", "novembre", "dicembre")

P_PLAYSTATION = ("playstation", "ps5", "ps4", "psvr", "ps vr", "dualsense", "sony interactive")

# --- PS Plus ---
P_PLUS = ("playstation plus", "ps plus", "psplus", "ps+")
# i giochi del mese (Essential): si riscattano entro il mese, per questo avvisano subito
P_PLUS_MESE = ("giochi del mese", "giochi mensili", "giochi gratis", "giochi gratuiti",
               "monthly games", "essential", "da riscattare", "riscattabili") + \
              tuple(f"giochi di {m}" for m in MESI_IT) + tuple(f"plus {m}" for m in MESI_IT)
# il catalogo Extra e Premium: arriva a meta' mese, va nel riassunto della sera
P_PLUS_CATALOGO = ("plus extra", "plus premium", "extra e premium", "extra/premium",
                   "extra o premium", "extra and premium", "catalogo", "game catalog",
                   "game catalogue", "classics", "classici")
# Per avvisare subito serve un ANNUNCIO, non un articolo che ne parla. L'11 dicembre
# 2026 il primo controllo vero ha avvisato per «previsioni e speculazioni sui giochi
# gratis di gennaio» e «quando saranno annunciati?»: tre speculazioni, zero annunci,
# e la pausa di 20 giorni avrebbe poi zittito l'annuncio vero.
P_ANNUNCIO = ("annunciat", "svelat", "ufficial", "ecco i giochi", "ecco i nuovi", "ecco l'elenco",
              "elenco completo", "lista completa", "sono disponibili", "disponibili da",
              "disponibili ora", "ora disponibili", "riscattabili", "da riscattare",
              "announced", "revealed", "confirmed", "available now", "giochi mensili")
# Speculazioni e domande: valgono per PS Plus e per i saldi
P_SPECULAZIONE = ("previsioni", "previsione", "speculazion", "pronostic", "predizion",
                  "prediction", "quando saranno", "quando annunciano", "quando arrivano",
                  "quando escono", "quando iniziano", "quando partono", "quali saranno",
                  "potrebbero", "could be", "might be", "rumor", "rumour", "leak", "indiscrezion",
                  "wishlist", "speriamo", "vorremmo", "ci aspettiamo", "cosa aspettarsi")


def e_speculazione(titolo, testo):
    """Un titolo con il punto interrogativo non annuncia niente: chiede."""
    return "?" in titolo or contiene(testo, P_SPECULAZIONE)


# Per il semaforo PS6 serve una regola piu' stretta di P_SPECULAZIONE, che contiene
# «quando arrivano»: «I preordini PS6 sono aperti, ecco quando arrivano le console»
# e' una notizia vera e non deve essere zittita.
#
# IL DIFETTO PIU' GRAVE TROVATO, presente dall'8 dicembre: «PS6 preorders: when will
# they go live at PlayStation Direct?» contiene «go live» e accendeva il ROSSO con
# «PREORDINA ADESSO». Nei mesi prima del lancio articoli cosi' escono a decine. E poi,
# il giorno vero, il semaforo era gia' rosso e la notizia vera non suonava piu'.
P_SPECULAZIONE_PS6 = ("when will", "when do", "when does", "when are", "could open",
                      "could go live", "might", "expected to", "rumor", "rumour", "leak",
                      "indiscrezion", "previsioni", "potrebbero", "dovrebbero", "si dice",
                      "insider", "reportedly", "speculazion", "pronostic")


def e_speculazione_ps6(titolo, testo):
    return "?" in titolo or contiene(testo, P_SPECULAZIONE_PS6)

# --- PlayStation Store ---
P_STORE = ("playstation store", "ps store", "psstore")
# i grandi saldi: avviso subito, ma una volta sola per evento (vedi PAUSA_SALDI).
# «al via», «dà il via», «the game awards» aggiunti dopo il primo controllo vero:
# «Il PlayStation Store dà il via agli sconti dei The Game Awards» era un saldo
# su tutto il negozio, fino al 90%, e non era stato riconosciuto.
P_SALDI_GRANDI = ("saldi", "days of play", "black friday", "cyber monday", "mega march",
                  "mid-year", "meta anno", "holiday sale", "spring sale", "summer sale",
                  "offerte di natale", "offerte di fine anno", "offerte di primavera",
                  "festival delle offerte", "al via", "da il via", "partono gli sconti",
                  "iniziano gli sconti", "the game awards", "sconti di fine anno", "promozione")
# Ogni saldo ha il suo nome: la pausa vale per QUEL saldo. I saldi dei The Game
# Awards a meta' dicembre non devono zittire quelli di fine anno una settimana dopo.
SALDI_EVENTI = (
    ("game awards", ("game awards",)),
    ("natale", ("natale", "natalizi", "christmas", "holiday")),
    ("fine anno", ("fine anno", "capodanno", "end of year", "new year")),
    ("days of play", ("days of play",)),
    ("black friday", ("black friday", "cyber monday")),
    ("mega march", ("mega march",)),
    ("meta anno", ("meta anno", "mid-year", "mid year")),
    ("primavera", ("primavera", "spring")),
    ("estate", ("estate", "estivi", "summer")),
)


def evento_saldi(testo):
    for nome, parole in SALDI_EVENTI:
        if contiene(testo, parole):
            return nome
    return "generico"
P_SCONTO = ("sconto", "sconti", "scontato", "scontati", "in offerta", "offerte", "ribasso",
            "minimo storico", "meta prezzo", "a prezzo ridotto", "price drop", "discount",
            "deals", "on sale")

# --- uscite ed esclusive ---
P_ESCLUSIVA = ("esclusiva", "esclusivo", "esclusivi", "esclusive", "exclusive", "first party",
               "first-party", "playstation studios")
# gli studi di Sony: se ne parla, e' gia' una notizia PlayStation
P_STUDI = ("naughty dog", "insomniac", "santa monica studio", "guerrilla games", "sucker punch",
           "housemarque", "bungie", "bend studio", "polyphony", "team asobi", "media molecule",
           "haven studios", "firesprite", "nixxes", "bluepoint", "fairgames")
# le serie di Sony
P_SERIE_SONY = ("god of war", "the last of us", "uncharted", "horizon forbidden", "horizon zero",
                "horizon steel", "spider-man", "spiderman", "ghost of tsushima", "ghost of yotei",
                "gran turismo", "ratchet", "returnal", "saros", "astro bot", "marathon",
                "intergalactic", "wolverine", "death stranding", "days gone", "demons souls",
                "destiny 2", "helldivers", "killzone", "infamous", "sackboy", "mlb the show",
                "until dawn", "stellar blade", "rise of the ronin")
# le grandi serie degli altri: quelle che di solito si chiamano «tripla A»
P_GRANDI_SERIE = ("gta 6", "gta vi", "grand theft auto", "call of duty", "assassins creed",
                  "resident evil", "final fantasy", "metal gear", "elden ring", "fromsoftware",
                  "battlefield", "ea sports fc", "monster hunter", "red dead", "elder scrolls",
                  "cyberpunk", "the witcher", "street fighter", "tekken", "mortal kombat",
                  "kingdom hearts", "dragon quest", "silent hill", "star wars", "hogwarts legacy",
                  "batman", "007 first light", "borderlands", "indiana jones", "black myth",
                  "crimson desert", "ghost recon", "far cry", "tomb raider", "mass effect",
                  "dragon age", "hitman", "the elder scrolls")
P_TRIPLA_A = ("tripla a", "tripla-a", "aaa", "kolossal", "blockbuster")
# «Importante» tra le uscite solo per le notizie vere: annunci, date, rinvii,
# grandi eventi, vendite. Al primo controllo vero era «importante» tutto quello
# che nominava una serie Sony, compresi un anniversario e una promo di patatine.
P_NOTIZIA_GROSSA = ("annunciat", "annuncio", "announced", "announces", "announcement",
                    "reveal", "svelat", "data di uscita", "release date", "uscira",
                    "uscita fissata", "arriva il", "in arrivo il", "esce il", "rinviat",
                    "rimandat", "delay", "slitta", "state of play", "playstation showcase",
                    "showcase dedicat", "evento dedicat", "presentat", "disponibile da oggi",
                    "disponibile ora", "ora disponibile", "out now", "launches today",
                    "available now", "copie vendute", "milioni di copie", "vendite")
# Cose che non sono notizie: guide, anniversari, gadget, offerte su Amazon, regali.
# Valgono per tutto tranne PS6: «guida al preordine PS6» resta dentro.
P_RUMORE = ("come risolvere", "risolvere i problemi", "la guida", "guida ai", "guida al",
            "guida completa", "guida per", "trucchi", "walkthrough", "how to", "tips and tricks",
            "collectors edition", "su amazon", "snack", "merchandise", "action figure",
            "gadget", "wrap-up", "wrap up", "statistiche playstation", "compie", "anniversario",
            "anni fa", "regali", "gift guide", "quiz", "sondaggio", "meme")
# i riepiloghi delle uscite: «i giochi in uscita a dicembre», «le uscite della settimana»
P_RIEPILOGO = ("giochi in uscita", "uscite della settimana", "uscite del mese", "nuove uscite",
               "new releases", "releases this week", "in arrivo questa settimana") + \
              tuple(f"uscite di {m}" for m in MESI_IT) + tuple(f"in uscita a {m}" for m in MESI_IT)

CONSOLE = ("console", "playstation", "sony", "xbox", "ps5", "ps6", "nintendo")

# Quanti giorni di silenzio dopo un avviso subito. Senza queste pause, una sola
# notizia (i giochi del mese, i saldi di Natale) diventerebbe dieci notifiche,
# perche' ogni sito la riprende con parole sue nei giorni successivi.
PAUSA_PLUS = 20     # annuncio e disponibilita' dei giochi del mese: un evento solo
PAUSA_SALDI = 10    # un grande saldo dura 1-3 settimane: un avviso all'inizio basta

# Il riassunto della sera parte una volta al giorno, in questa finestra.
SERA_DALLE = (18, 30)   # ore, minuti

# Domini di cui ci si fida. Il primo gruppo e' Sony stessa: la' e' tutto ufficiale.
DOMINI_UFFICIALI = ("blog.playstation.com", "blog.it.playstation.com", "playstation.com",
                    "direct.playstation.com", "sonyinteractive.com", "sie.com", "sony.com",
                    "sony.net")

DOMINI_SERI = ("bloomberg.com", "reuters.com", "nikkei.com", "ft.com", "wsj.com",
               "videogameschronicle.com", "eurogamer.it", "eurogamer.net", "digitalfoundry.net",
               "multiplayer.it", "spaziogames.it", "everyeye.it", "smartworld.it",
               "tuttotech.net", "punto-informatico.it", "hdblog.it", "dday.it", "tomshw.it",
               "hwupgrade.it", "techradar.com", "theverge.com", "arstechnica.com",
               "gamesindustry.biz", "ign.com", "gamespot.com", "pushsquare.com",
               "trendforce.com", "notebookcheck.net", "engadget.com", "polygon.com",
               "kotaku.com", "gematsu.com", "ilsole24ore.com", "corriere.it", "repubblica.it",
               "ansa.it", "wired.it", "dealabs.com", "insider-gaming.com",
               # aggiunti dopo il primo controllo vero, visti tra i risultati
               "extremetech.com", "wccftech.com", "screenrant.com", "techzilla.it",
               "gamingpark.it", "videogamer.com", "tweaktown.com", "guru3d.com",
               "pcgamer.com", "vg247.com", "gamesradar.com", "digitaltrends.com",
               "tomshardware.com", "overclock3d.net", "gamereactor.it", "igizmo.it",
               "ilfattoquotidiano.it", "lastampa.it", "sole24ore.com", "androidworld.it",
               "gamesource.it", "gamesvillage.it", "ps5brasil.com", "videogiochi.com")

# Siti che tirano solo clic: le loro notizie restano fuori.
DOMINI_NO = ("msn.com", "news.google.com/topics", "youtube.com", "facebook.com", "x.com",
             "twitter.com", "reddit.com", "quora.com", "pinterest.")

# ----------------------------------------------------------------------------
# Le fonti
# ----------------------------------------------------------------------------

def gnews(query, lingua="it"):
    """Indirizzo di una ricerca su Google News in formato RSS. Senza chiavi, senza limiti."""
    from urllib.parse import quote
    q = quote(query, safe=":+")
    if lingua == "it":
        return f"https://news.google.com/rss/search?q={q}&hl=it&gl=IT&ceid=IT:it"
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


FONTI = [
    # --- la spina dorsale: Google News, che raccoglie tutti i siti in una volta ---
    {"nome": "Google News (PS6, italiano)", "tema": "ps6",
     "url": gnews('"PlayStation 6" OR "PS6" when:3d', "it")},
    {"nome": "Google News (PS6, inglese)", "tema": "ps6",
     "url": gnews('"PlayStation 6" OR "PS6" when:3d', "en")},
    {"nome": "Google News (preordini, italiano)", "tema": "preordini",
     "url": gnews('("PS6" OR "PlayStation 6") (preordini OR preordine OR prenotazione OR avvisami) when:5d', "it")},
    {"nome": "Google News (preordini, inglese)", "tema": "preordini",
     "url": gnews('("PS6" OR "PlayStation 6") (preorder OR "pre-order" OR preorders) when:5d', "en")},
    {"nome": "Google News (caro chip, italiano)", "tema": "chip",
     "url": gnews('(DRAM OR RAM OR memorie OR NAND) (prezzi OR aumento OR carenza) (console OR PlayStation OR Sony) when:5d', "it")},
    {"nome": "Google News (caro chip, inglese)", "tema": "chip",
     "url": gnews('(DRAM OR NAND OR memory) (price OR prices OR shortage) (console OR PlayStation OR Sony) when:5d', "en")},
    {"nome": "Google News (eventi Sony)", "tema": "ps6",
     "url": gnews('Sony PlayStation ("State of Play" OR showcase OR presentazione) when:3d', "it")},

    # --- fonti dirette. Se una smette di rispondere, la pagina lo dice. ---
    {"nome": "PlayStation Blog Italia", "tema": "ps6", "ufficiale": True,
     "url": "https://blog.it.playstation.com/feed/", "solo_se_pertinente": True},
    # Il blog inglese e VGC solo per PS6: per giochi, sconti e PS Plus basta il blog
    # italiano. Al primo controllo vero il blog pubblicava lo stesso articolo in due
    # lingue («Gran Turismo 7 Spec IV arriva domani» / «...launches today») e il
    # radar li prendeva tutti e due, perche' il confronto dei titoli non vede le lingue.
    {"nome": "PlayStation Blog", "tema": "ps6", "ufficiale": True, "solo_ps6": True,
     "url": "https://blog.playstation.com/feed/", "solo_se_pertinente": True},
    {"nome": "Video Games Chronicle", "tema": "ps6", "solo_ps6": True,
     "url": "https://www.videogameschronicle.com/feed/", "solo_se_pertinente": True},
    {"nome": "Multiplayer.it", "tema": "ps6",
     "url": "https://multiplayer.it/feed/rss/news/", "solo_se_pertinente": True},
    # Eurogamer.it e TrendForce avevano feed diretti che non rispondevano
    # (nessuna voce e 404 al primo controllo vero): li prendo da Google News.
    {"nome": "TrendForce (via Google News)", "tema": "chip",
     "url": gnews('site:trendforce.com (DRAM OR NAND OR memory) when:7d', "en")},
    {"nome": "Eurogamer e Multiplayer (via Google News)", "tema": "ps6",
     "url": gnews('(site:eurogamer.it OR site:multiplayer.it OR site:spaziogames.it) '
                  '("PS6" OR "PlayStation 6") when:7d', "it")},

    # --- giochi, sconti e PS Plus (aggiunti l'11 dicembre 2026) ---
    # Il PlayStation Blog qui sopra e' la fonte ufficiale di tutte e tre le cose:
    # annuncia i giochi del mese, il catalogo Extra/Premium e i saldi. Queste
    # ricerche servono a prendere anche chi ne parla prima o meglio.
    {"nome": "Google News (PS Plus, giochi del mese)", "tema": "plus",
     "url": gnews('("PlayStation Plus" OR "PS Plus") ("giochi del mese" OR "giochi gratis" '
                  'OR Essential OR mensili) when:7d', "it")},
    {"nome": "Google News (PS Plus Extra e Premium)", "tema": "plus",
     "url": gnews('("PlayStation Plus" OR "PS Plus") (Extra OR Premium) (catalogo OR giochi) when:7d', "it")},
    {"nome": "Google News (sconti PS Store)", "tema": "sconti",
     "url": gnews('("PlayStation Store" OR "PS Store") (saldi OR sconti OR offerte OR promozione) when:3d', "it")},
    {"nome": "Google News (esclusive PlayStation)", "tema": "giochi",
     "url": gnews('(PS5 OR PlayStation) (esclusiva OR "PlayStation Studios" OR "first party") when:3d', "it")},
    # in italiano: in inglese restituiva 45 voci, 35 da siti sconosciuti, e le stesse
    # notizie gia' coperte dai siti italiani
    {"nome": "Google News (studi Sony)", "tema": "giochi",
     "url": gnews('("Naughty Dog" OR Insomniac OR "Santa Monica Studio" OR "Guerrilla Games" '
                  'OR "Sucker Punch" OR Housemarque OR Bungie OR "Bend Studio" OR Polyphony '
                  'OR "Team Asobi") when:3d', "it")},
    {"nome": "Google News (uscite PS5)", "tema": "giochi",
     "url": gnews('(PS5 OR PlayStation) ("giochi in uscita" OR "uscite della settimana" '
                  'OR "nuove uscite" OR "tripla A") when:7d', "it")},
]

# Pagine sorvegliate: si guarda se compare la PS6 dove si compra.
# "controllo" e' una parola che DEVE esserci perche' il controllo valga: se manca,
# vuol dire che l'indirizzo e' cambiato o che il negozio ci ha bloccati, e la pagina
# lo segnala come «da controllare» invece di dire falsamente «nessun segnale».
#
# ATTENZIONE, lezione imparata sul campo: NON si cerca dentro l'HTML grezzo.
# Cercavo la stringa "ps6" in tutta la pagina di Amazon: in un megabyte di codice
# minificato quelle tre lettere compaiono per caso (dentro token, nomi di classi,
# dati codificati), e il 8 dicembre 2026 hanno fatto scattare un falso «PREORDINA
# ADESSO». Ora si guarda solo il testo visibile e si pretendono parole intere.
#
P_SENTINELLA = (r"\bplaystation\s*6\b", r"\bps\s*6\b", r"\bplaystation\s*six\b")

# Per dire «si puo' preordinare» non basta che PS6 compaia nella pagina: deve
# esserci vicino un pulsante d'acquisto. Una pagina puo' nominare la PS6 per mille
# motivi (un banner «in arrivo», un articolo); solo con «preordina» accanto e'
# davvero il momento.
#
# Solo parole da PREORDINE: «aggiungi al carrello» c'e' sotto ogni PS5 in vendita,
# e un banner «PS6 in arrivo» accanto a una PS5 farebbe scattare un falso allarme.
# Il giorno buono, sul pulsante ci sara' scritto «Preordina».
P_COMPRA = ("preordina", "pre-ordina", "preordine", "pre-order", "preorder",
            "prenota ora", "prenotala")
VICINO = 120   # caratteri di distanza massima tra «PS6» e il pulsante

SENTINELLE = [
    {"nome": "PlayStation Direct", "url": "https://direct.playstation.com/it-it/",
     "controllo": "playstation"},
    # AMAZON TOLTO l'11 dicembre 2026. Cercavo «playstation 6» nella ricerca di
    # Amazon e poi controllavo se la pagina conteneva «playstation 6»: ovviamente
    # si', perche' Amazon scrive «Risultati per: playstation 6». Un circolo vizioso.
    # In tre giorni: due falsi allarmi (8 dicembre rosso, 9 dicembre giallo) e zero
    # segnali veri, piu' meta' delle volte la porta chiusa (503). Per Amazon vale
    # l'email «Avvisami», che arriva da loro.
    #
    # MediaWorld (403), GameStop (irraggiungibile) e Unieuro (pagina diversa) bloccano
    # i programmi automatici: al primo controllo erano tutti e tre rossi. Tolti, perche'
    # tre righe sempre rosse insegnano solo a non guardare piu' il pannello. Per quei
    # negozi vale l'email «Avvisami», che arriva da loro e non dipende da qui.
]

FASI = ["Voci", "Annunciata", "Data e prezzo", "Preordini", "Al lancio"]

# ----------------------------------------------------------------------------
# Attrezzi
# ----------------------------------------------------------------------------

def adesso():
    return datetime.now(ROMA)


def iso(d=None):
    return (d or adesso()).replace(microsecond=0).isoformat()


def piatto(s):
    """Minuscolo, senza accenti e senza apostrofi, spazi normali.

    Toglie anche gli apostrofi, e li toglie da tutte e due le parti del confronto:
    cosi' «e' ufficiale», «è ufficiale» e «e ufficiale» diventano la stessa cosa, e
    uno schema scritto con l'apostrofo non smette di funzionare per un accento.
    """
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("’", "").replace("‘", "").replace("'", "").replace("`", "")
    s = s.replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).lower().strip()


def pulisci(s, taglia=0):
    s = re.sub(r"<[^>]+>", " ", str(s or ""))
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
          .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">")
          .replace("&#8217;", "'").replace("&hellip;", "…"))
    s = re.sub(r"\s+", " ", s).strip()
    if taglia and len(s) > taglia:
        s = s[:taglia].rsplit(" ", 1)[0] + "…"
    return s


def dominio(url):
    m = re.match(r"https?://([^/]+)", str(url or ""))
    return (m.group(1).lower().removeprefix("www.") if m else "")


def indirizzo_pagina():
    """L'indirizzo del sito pubblicato, ricavato dal nome del repository.

    Serve perche' toccando la notifica si deve aprire il RADAR, non il magazzino
    del codice su GitHub: li' ci sono le istruzioni tecniche, non le notizie.
    """
    if not REPO or "/" not in REPO:
        return ""
    utente, nome = REPO.split("/", 1)
    if nome.lower() == f"{utente.lower()}.github.io":
        return f"https://{nome.lower()}/"
    return f"https://{utente.lower()}.github.io/{nome}/"


def radice(dominio_intero):
    """«videogameschronicle.com» -> «videogameschronicle»."""
    return dominio_intero.split(".")[0]


def in_elenco(dom, nome, elenco):
    """Vero se il dominio o il NOME dell'editore corrispondono a un sito dell'elenco.

    Il nome serve perche' Google News a volte da' solo quello: «Everyeye» deve
    valere quanto «everyeye.it», altrimenti una fonte seria passa per sconosciuta.
    """
    if dom and any(d in dom for d in elenco):
        return True
    n = re.sub(r"[^a-z0-9]", "", piatto(nome))
    n = NOMI_BREVI.get(n, n)
    if len(n) < 3:
        return False
    for d in elenco:
        r = radice(d)
        # uguaglianza esatta anche per i nomi di tre lettere (IGN, WSJ); i pezzi
        # di parola solo per i nomi lunghi, altrimenti «ign» starebbe ovunque
        if len(r) >= 3 and (n == r or (len(n) > 5 and n in r) or (len(r) > 5 and r in n)):
            return True
    return False


# Sigle con cui Google News a volte chiama i siti, quando non manda l'indirizzo.
NOMI_BREVI = {"vgc": "videogameschronicle", "gi": "gamesindustry", "df": "digitalfoundry",
              "psblog": "playstation"}


def chiave_url(url):
    """Stessa regola che usava il Radar su Claude, cosi' le notizie travasate combaciano."""
    u = re.sub(r"^https?://", "", str(url or "")).removeprefix("www.")
    return re.sub(r"[^A-Za-z0-9\-._]", "_", u)[:120]


FERMA = {"il", "lo", "la", "i", "gli", "le", "un", "uno", "una", "di", "a", "da", "in",
         "con", "su", "per", "tra", "fra", "e", "ed", "o", "ma", "che", "non", "del",
         "della", "dei", "delle", "al", "alla", "ai", "dal", "nel", "nella", "si", "sono",
         "e'", "the", "of", "to", "and", "for", "in", "on", "is", "are", "be", "will",
         "with", "as", "at", "by", "it", "its", "this", "that", "from", "has", "have"}


def parole_chiave(titolo):
    t = re.sub(r"[^a-z0-9 ]", " ", piatto(titolo))
    return {w for w in t.split() if len(w) > 2 and w not in FERMA}


def somiglianza(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def e_doppione(titolo, testo, tok, titoli_recenti):
    """Stessa notizia gia' vista, ripresa da un altro sito con parole sue?

    ATTENZIONE, il difetto piu' grave trovato l'11 dicembre 2026, presente dall'8:
    «PS6 preorders are live now at PlayStation Direct» somiglia 0,62 a «PS6
    preorders: when will they go live at PlayStation Direct?», uscito giorni prima.
    Con la soglia a 0,55 la notizia dei preordini aperti sarebbe stata SCARTATA come
    doppione. Per questo le notizie PS6 sui preordini non si scartano mai per
    somiglianza: meglio un doppione in pagina che perdere l'avviso.
    """
    ps6 = parla_di_ps6(testo)
    if ps6 and contiene(testo, P_PRE_APERTI + P_PRE_PRONTI + P_PRE):
        return False
    for t in titoli_recenti:
        if somiglianza(tok, t) >= 0.55:
            return True
        # Fuori da PS6 si e' piu' severi: se il titolo piu' corto sta quasi tutto
        # dentro l'altro, e' la stessa notizia («God of War Laufey torna con il
        # trailer della storia» / «Il nuovo trailer della storia di God of War Laufey»).
        if not ps6 and min(len(tok), len(t)) >= 4 and len(tok & t) / min(len(tok), len(t)) >= 0.75:
            return True
    return False


def contiene(testo, parole):
    """Vero se nel testo c'e' almeno una delle parole. Appiattisce anche gli schemi,
    cosi' accenti e apostrofi non possono piu' far fallire un confronto."""
    t = piatto(testo)
    return any(p in t for p in (piatto(x) for x in parole) if p)


def data_di(voce):
    for campo in ("published_parsed", "updated_parsed"):
        t = voce.get(campo)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc).astimezone(ROMA).strftime("%Y-%m-%d")
            except Exception:
                pass
    return adesso().strftime("%Y-%m-%d")


# ----------------------------------------------------------------------------
# Lettura delle fonti
# ----------------------------------------------------------------------------

def leggi_feed(url):
    try:
        r = requests.get(url, timeout=ATTESA, headers={
            "User-Agent": UA,
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        })
        if r.status_code != 200:
            return None, f"risposta {r.status_code}"
        d = feedparser.parse(r.content)
        if not d.entries:
            return [], "nessuna voce"
        return d.entries, ""
    except requests.Timeout:
        return None, "troppo lenta"
    except Exception as e:
        return None, type(e).__name__


def notizia_da_voce(voce, fonte):
    """Trasforma una voce di feed nella forma che usa la pagina."""
    titolo = pulisci(voce.get("title"), 180)
    url = (voce.get("link") or "").strip()
    if not titolo or not url.startswith("http"):
        return None

    # Google News scrive «Titolo - Editore» e mette l'editore anche a parte.
    editore, dom_editore = "", ""
    src = voce.get("source")
    if isinstance(src, dict):
        editore = pulisci(src.get("title"))
        # ATTENZIONE: con Google News il link e' un rimando di news.google.com.
        # Il sito vero sta qui dentro. Senza questa riga ogni notizia risulterebbe
        # pubblicata da «news.google.com», nessuna fonte sarebbe riconosciuta come
        # seria e nessuna notifica partirebbe mai.
        dom_editore = dominio(src.get("href") or src.get("url") or "")
        if dom_editore in ("news.google.com", "google.com"):
            dom_editore = ""
    if editore and titolo.endswith(" - " + editore):
        titolo = titolo[: -len(" - " + editore)].strip()
    elif " - " in titolo and not editore:
        testa, coda = titolo.rsplit(" - ", 1)
        if len(coda) < 40 and len(testa) > 25:
            titolo, editore = testa.strip(), coda.strip()

    riassunto = pulisci(voce.get("summary") or voce.get("description"), 260)
    if piatto(riassunto) == piatto(titolo):
        riassunto = ""

    return {
        "titolo": titolo,
        "url": url,
        "fonte": editore or fonte.get("nome", dominio(url)) or dominio(url),
        "dominio": dom_editore or dominio(url),
        "riassunto": riassunto,
        "data": data_di(voce),
        "trovata": iso(),
        "tema": fonte.get("tema", "ps6"),
        "ufficiale_per_dominio": bool(fonte.get("ufficiale")),
    }


def parla_di_ps6(testo):
    """La domanda che viene prima di tutte le altre.

    Solo le notizie che parlano di PS6 possono muovere il semaforo dei preordini.
    Prima dell'allargamento non serviva chiederselo, perche' passavano solo notizie
    PS6; adesso passano anche i giochi, e «i preordini di Saros sono aperti» non
    deve far gridare «PREORDINA ADESSO».
    """
    return contiene(testo, P_PS6 + P_NUOVA)


def parla_di_playstation(testo):
    if contiene(testo, P_PLAYSTATION):
        return True
    # «Sony» da sola puo' essere televisori o telefoni: serve anche un gioco
    return contiene(testo, ("sony",)) and contiene(
        testo, ("gioco", "giochi", "game", "videogioc", "console"))


def pertinente(n):
    """Tiene fuori il rumore, senza farsi scappare il pesce grosso."""
    testo = n["titolo"] + " " + n["riassunto"]
    dom = n.get("dominio") or dominio(n["url"])
    ufficiale = n.get("ufficiale_per_dominio") or in_elenco(dom, n["fonte"], DOMINI_UFFICIALI)

    # --- PS6 ---
    # dice «PS6» o «PlayStation 6»: passa sempre
    if contiene(testo, P_PS6):
        return True
    # parla della prossima console senza nominarla: passa se e' Sony a parlare,
    # o se la notizia nomina Sony o PlayStation
    if contiene(testo, P_NUOVA) and (ufficiale or contiene(testo, ("playstation", "sony"))):
        return True
    # caro chip: solo se tocca le console
    if n["tema"] == "chip" and parla_di_chip(testo) and contiene(testo, CONSOLE):
        return not contiene(testo, P_RUMORE)

    # --- da qui in giu' niente PS6: guide, anniversari, gadget e regali restano fuori ---
    if contiene(testo, P_RUMORE):
        return False

    # --- PS Plus e PlayStation Store ---
    if contiene(testo, P_PLUS):
        return True
    if contiene(testo, P_STORE) and contiene(testo, P_SCONTO + P_SALDI_GRANDI):
        return True

    # --- uscite ed esclusive ---
    # gli studi e le serie di Sony sono PlayStation per definizione
    if contiene(testo, P_STUDI + P_SERIE_SONY):
        return True
    # il resto solo se c'entra PlayStation, e solo se e' grosso: esclusive, tripla A,
    # grandi serie, grandi eventi, o i riepiloghi delle uscite. Le singole uscite
    # dei giochi piccoli restano fuori: sul blog di Sony ce ne sono dieci al giorno.
    if (ufficiale or parla_di_playstation(testo)) and contiene(
            testo, P_ESCLUSIVA + P_GRANDI_SERIE + P_TRIPLA_A + P_GRANDE_EVENTO + P_RIEPILOGO):
        return True
    return False


def classifica(n):
    """Decide tema, attendibilita', importanza e quando avvisare.

    Nessuna IA: solo le regole qui sopra. Il campo «avviso» dice cosa farne:
      subito  -> notifica appena trovata
      sera    -> nel riassunto della sera
      pagina  -> solo nella pagina, nessuna notifica
    «importanza» invece decide l'etichetta rossa «Importante» nella pagina e,
    quando e' «bassa», che la notizia viene da un sito che non conosciamo.
    """
    testo = n["titolo"] + " " + n["riassunto"]
    dom = n.get("dominio") or dominio(n["url"])
    ufficiale_sony = n.get("ufficiale_per_dominio") or in_elenco(dom, n["fonte"], DOMINI_UFFICIALI)
    serio = ufficiale_sony or in_elenco(dom, n["fonte"], DOMINI_SERI)
    ps6 = parla_di_ps6(testo)

    # --- tema: PS6 prima di tutto, poi il resto ---
    if ps6 and contiene(testo, P_PRE):
        tema = "preordini"
    elif ps6:
        tema = "ps6"
    elif contiene(testo, P_STORE) and contiene(testo, P_SALDI_GRANDI):
        tema = "sconti"        # i grandi saldi vincono anche se nominano PS Plus
    elif contiene(testo, P_PLUS):
        tema = "plus"
    elif contiene(testo, P_STORE) and contiene(testo, P_SCONTO):
        tema = "sconti"
    elif parla_di_chip(testo) and contiene(testo, CONSOLE):
        tema = "chip"
    else:
        # quello che la fonte cercava, purche' non sia PS6: una notizia senza la
        # parola PS6 non puo' finire tra le notizie PS6
        tema = n["tema"] if n["tema"] in ("chip", "plus", "sconti", "giochi") else "giochi"
    n["tema"] = tema

    # --- attendibilita' ---
    if ufficiale_sony or (serio and contiene(testo, P_UFFICIALE) and not contiene(testo, P_VOCE)):
        n["tag"] = "ufficiale"
    elif contiene(testo, P_ANALISI) and not contiene(testo, P_VOCE):
        n["tag"] = "analisi"
    else:
        n["tag"] = "indiscrezione"

    # --- importanza e avviso, tema per tema ---
    if not serio:
        imp = "bassa"
    elif tema in ("ps6", "preordini"):
        if ufficiale_sony and contiene(testo, P_PS6 + P_NUOVA + P_GRANDE_EVENTO):
            imp = "alta"
        elif ((contiene(testo, P_PRE_APERTI) or contiene(testo, P_PRE_PRONTI))
              and not e_speculazione_ps6(n["titolo"], testo)):
            imp = "alta"
        elif n["tag"] == "ufficiale" and contiene(testo, P_DATA_PREZZO + P_EVENTO):
            imp = "alta"
        elif contiene(testo, P_RINVIO):
            imp = "alta"
        else:
            imp = "media"
    elif tema == "chip":
        # un aumento di prezzo delle console per colpa delle memorie tocca il budget
        imp = "alta" if contiene(testo, P_RINVIO) else "media"
    elif tema == "plus":
        # subito solo l'ANNUNCIO dei giochi del mese: dal blog di Sony, o con parole
        # da annuncio, e mai se e' una domanda o una previsione
        mese = contiene(testo, P_PLUS_MESE) and not contiene(testo, P_PLUS_CATALOGO)
        annuncio = (ufficiale_sony or contiene(testo, P_ANNUNCIO)) and not e_speculazione(n["titolo"], testo)
        imp = "alta" if (mese and annuncio) else "media"
    elif tema == "sconti":
        grande = contiene(testo, P_SALDI_GRANDI) and not e_speculazione(n["titolo"], testo)
        imp = "alta" if grande else "media"
    else:  # giochi
        # «importante» solo se e' un gioco grosso E una notizia vera (annuncio, data,
        # rinvio, grande evento, vendite): non basta nominare God of War
        grosso = contiene(testo, P_ESCLUSIVA + P_STUDI + P_SERIE_SONY + P_GRANDI_SERIE + P_TRIPLA_A)
        notizia = contiene(testo, P_NOTIZIA_GROSSA) or (ufficiale_sony and contiene(testo, P_GRANDE_EVENTO))
        imp = "alta" if (grosso and notizia) else "media"
    n["importanza"] = imp

    if imp == "bassa":
        n["avviso"] = "pagina"
    elif tema in ("ps6", "preordini"):
        n["avviso"] = "subito"                       # PS6: sempre subito, come prima
    elif tema in ("plus", "sconti", "chip") and imp == "alta":
        n["avviso"] = "subito"                       # giochi del mese, grandi saldi, rincari
    else:
        n["avviso"] = "sera"                         # tutto il resto, la sera

    n.pop("ufficiale_per_dominio", None)
    n.pop("dominio", None)
    return n


# ----------------------------------------------------------------------------
# Pagine sorvegliate
# ----------------------------------------------------------------------------

def testo_visibile(html):
    """Butta via script, fogli di stile e tutti i tag: resta quello che si legge.

    E' il cuore della correzione del falso allarme: dentro <script> e negli
    attributi c'e' di tutto, e cercarci parole porta solo a sbagliare.
    """
    h = re.sub(r"(?is)<(script|style|noscript|template)[^>]*>.*?</\1>", " ", html)
    h = re.sub(r"(?is)<!--.*?-->", " ", h)
    h = re.sub(r"(?s)<[^>]+>", " ", h)
    return piatto(pulisci(h))


def si_puo_comprare(testo):
    """Vero se accanto a «PS6» c'e' un pulsante d'acquisto o di preordine."""
    for m in re.finditer("|".join(P_SENTINELLA), testo):
        finestra = testo[max(0, m.start() - VICINO): m.end() + VICINO]
        if any(p in finestra for p in P_COMPRA):
            return True
    return False


def guarda_sentinelle():
    esiti = []
    for s in SENTINELLE:
        e = {"nome": s["nome"], "url": s["url"], "stato": "", "trovato": False, "compra": False}
        try:
            r = requests.get(s["url"], timeout=ATTESA, headers={
                "User-Agent": UA,
                "Accept-Language": "it-IT,it;q=0.9",
                "Accept": "text/html,application/xhtml+xml",
            })
            if r.status_code != 200:
                e["stato"] = f"da controllare (risposta {r.status_code})"
            else:
                testo = testo_visibile(r.text)
                if s["controllo"] and s["controllo"] not in testo:
                    e["stato"] = "da controllare (pagina diversa dal previsto)"
                elif any(re.search(p, testo) for p in P_SENTINELLA):
                    e["trovato"] = True
                    e["compra"] = si_puo_comprare(testo)
                    e["stato"] = ("PS6 compare con un pulsante di preordine" if e["compra"]
                                  else "PS6 compare nella pagina (senza pulsante d'acquisto)")
                else:
                    e["stato"] = "nessun segnale"
        except requests.Timeout:
            e["stato"] = "da controllare (troppo lenta)"
        except Exception:
            e["stato"] = "da controllare (non raggiungibile)"
        esiti.append(e)
    return esiti


# ----------------------------------------------------------------------------
# Semaforo e fase
# ----------------------------------------------------------------------------

ORE_RIENTRO = 48   # dopo quante ore un giallo da solo avvistamento si spegne


def aggiorna_semaforo(stato, nuove, sentinelle):
    """Il semaforo sale da solo, ma non scende mai da solo: scendere e' una decisione
    tua, non di uno script. Si corregge a mano in docs/dati.json se serve.

    UNA eccezione, nata dal 9 dicembre 2026: un giallo acceso SOLTANTO da un
    avvistamento in negozio, che non si ripete e che nessuna notizia conferma, si
    spegne da solo dopo ORE_RIENTRO ore. Quel giorno un falso avvistamento su Amazon
    ha lasciato il semaforo giallo per tre giorni, con scritto «ci siamo quasi».
    """
    ordine = ["non-ancora", "preparati", "adesso", "chiusi"]
    prima = stato.get("preordine", "non-ancora")
    if prima not in ordine:
        prima = "non-ancora"

    # Possono muovere il semaforo solo le notizie che (1) parlano di PS6 e (2) vengono
    # da una fonte seria o ufficiale. La (1) e' nuova: con giochi e sconti dentro,
    # «i preordini di Saros sono aperti» dal blog di Sony accendeva il rosso. La (2)
    # evita che un sito sconosciuto basti da solo a gridare «adesso».
    # E (3): non e' una domanda ne' una speculazione. «Quando apriranno i preordini?»
    # non dice che sono aperti.
    serie = [n for n in nuove
             if n["importanza"] != "bassa" and parla_di_ps6(n["titolo"] + " " + n["riassunto"])
             and not e_speculazione_ps6(n["titolo"], n["titolo"] + " " + n["riassunto"])]

    # --- cosa dicono i negozi ---
    # Due conferme di fila prima di gridare «adesso», e conta solo PS6 accanto a un
    # pulsante di preordine. Una pagina puo' ingannare una volta sola per sbaglio,
    # e gridare al lupo e' il modo piu' sicuro per far ignorare l'avviso vero. Al
    # primo avvistamento si passa al giallo e si avvisa comunque subito, quindi non
    # si perde tempo: cambia solo il tono.
    conferme = dict(stato.get("confermeNegozi") or {})
    acquisto = dict(stato.get("confermeAcquisto") or {})
    for s in sentinelle:
        conferme[s["nome"]] = (conferme.get(s["nome"], 0) + 1) if s["trovato"] else 0
        acquisto[s["nome"]] = (acquisto.get(s["nome"], 0) + 1) if s.get("compra") else 0
    # i negozi tolti non devono restare in memoria con un contatore vecchio
    nomi = {s["nome"] for s in sentinelle}
    stato["confermeNegozi"] = {k: v for k, v in conferme.items() if k in nomi}
    stato["confermeAcquisto"] = {k: v for k, v in acquisto.items() if k in nomi}
    colpiti = [s["nome"] for s in sentinelle if s["trovato"]]
    sicuri = [n for n in colpiti if acquisto.get(n, 0) >= 2]
    avvistamento = bool(colpiti) and not sicuri and any(conferme.get(n) == 1 for n in colpiti)

    livello_negozi, motivo_negozi = None, ""
    if sicuri:
        livello_negozi = "adesso"
        motivo_negozi = f"PS6 si puo' preordinare su {', '.join(sicuri)}: confermato due volte di fila"
    elif colpiti:
        livello_negozi = "preparati"
        motivo_negozi = f"PS6 sembra comparsa su {', '.join(colpiti)}: vai a controllare di persona"

    # --- cosa dicono le notizie (contano anche se un negozio ha gia' parlato) ---
    livello_notizie, motivo_notizie = None, ""
    for n in serie:
        if contiene(n["titolo"] + " " + n["riassunto"], P_PRE_APERTI):
            livello_notizie, motivo_notizie = "adesso", n["titolo"]
            break
    else:
        for n in serie:
            t = n["titolo"] + " " + n["riassunto"]
            if contiene(t, P_PRE_PRONTI) or (n["tag"] == "ufficiale" and contiene(t, P_EVENTO)):
                livello_notizie, motivo_notizie = "preparati", n["titolo"]
                break

    # --- il piu' alto vince, e non si scende mai (salvo il rientro qui sotto) ---
    dopo = max([prima] + [x for x in (livello_negozi, livello_notizie) if x], key=ordine.index)
    if livello_notizie and ordine.index(livello_notizie) >= ordine.index(livello_negozi or "non-ancora"):
        motivo = motivo_notizie
    else:
        motivo = motivo_negozi

    # ricordo se il giallo e' nato SOLO da un avvistamento, per poterlo spegnere
    fase_base = int(stato.get("fase") or 1)
    if livello_notizie or dopo == "adesso":
        stato.pop("gialloDaAvvistamento", None)        # confermato da altro: resta
    elif prima == "non-ancora" and dopo == "preparati":
        stato["gialloDaAvvistamento"] = {"quando": iso(), "fase": fase_base}

    giallo = stato.get("gialloDaAvvistamento")
    # le 48 ore si contano dall'ULTIMO avvistamento: se si ripete, il conto riparte
    if colpiti and isinstance(giallo, dict) and not livello_notizie and dopo == "preparati":
        giallo["quando"] = iso()
    if (prima == "preparati" and dopo == "preparati" and not colpiti
            and isinstance(giallo, dict)):
        try:
            acceso = datetime.fromisoformat(giallo.get("quando") or "")
            scaduto = adesso() - acceso >= timedelta(hours=ORE_RIENTRO)
        except (ValueError, TypeError):
            scaduto = False
        if scaduto:
            dopo = "non-ancora"
            motivo = ("l'avvistamento in negozio non si e' piu' ripetuto e nessuna notizia "
                      "lo ha confermato: era un falso allarme")
            fase_base = int(giallo.get("fase") or 1)
            stato.pop("gialloDaAvvistamento", None)

    # la fase del percorso sale di conseguenza, mai all'indietro (salvo il rientro)
    fase = fase_base
    if dopo == "adesso":
        fase = max(fase, 4)
    elif dopo == "preparati":
        fase = max(fase, 2)
    for n in serie:
        t = n["titolo"] + " " + n["riassunto"]
        if n["tag"] == "ufficiale":
            fase = max(fase, 2)
            if contiene(t, P_DATA_PREZZO):
                fase = max(fase, 3)
    stato["fase"] = min(5, max(1, fase))
    return dopo, prima, motivo, avvistamento


def cosa_fare(semaforo, stato):
    if semaforo == "adesso":
        return ("I preordini sembrano aperti. Apri subito i negozi qui sotto, "
                "controlla di persona e preordina. Non fidarti di siti sconosciuti.")
    if semaforo == "preparati":
        return ("Ci siamo quasi: c'e' una data o una pagina «Avvisami». Controlla adesso "
                "account, indirizzo, carta e budget, cosi' il giorno dei preordini non perdi minuti.")
    if semaforo == "chiusi":
        return "I preordini sono esauriti. Resto in ascolto sui rifornimenti."
    return ("Non c'e' ancora niente da preordinare. Intanto prepara account, pagamento e "
            "budget con il piano qui sotto: ti avviso io quando cambia qualcosa.")


# ----------------------------------------------------------------------------
# Notifica
# ----------------------------------------------------------------------------

def manda_notifica(titolo, corpo, priorita="default", click="", tag="satellite"):
    """Restituisce una frase che dice com'e' andata: finisce nella pagina, sotto
    «Stato delle fonti». Senza, per sapere se una notifica e' partita bisognava
    aprire i registri di GitHub."""
    if not NTFY_TOPIC:
        print("[ntfy] NTFY_TOPIC non impostato: notifica non inviata.")
        return "il segreto NTFY_TOPIC non è impostato su GitHub"
    testa = {
        "Title": titolo.encode("utf-8"),
        "Priority": priorita,
        "Tags": tag,
        "Markdown": "no",
    }
    if click.startswith("https://"):
        testa["Click"] = click
    try:
        r = requests.post(f"{NTFY_SERVER}/{NTFY_TOPIC}",
                          data=corpo.encode("utf-8")[:3900],
                          headers=testa, timeout=ATTESA)
        ok = 200 <= r.status_code < 300
        esito = "inviata" if ok else f"rifiutata da ntfy (risposta {r.status_code})"
        print(f"[ntfy] {esito}")
        return esito
    except Exception as e:
        print(f"[ntfy] errore: {type(e).__name__}")
        return f"non partita ({type(e).__name__})"


TEMI_PS6 = ("ps6", "preordini", "chip")


def componi(nuove, semaforo, prima, motivo, pagina, avvistamento=False):
    """La notifica PS6: poche righe, la cosa piu' importante per prima.

    Guarda solo le notizie PS6 (e i rincari da caro chip) da avvisare subito:
    giochi, sconti e PS Plus hanno le loro notifiche, o vanno nel riassunto.
    """
    da_dire = [n for n in nuove if n.get("tema") in TEMI_PS6 and n.get("avviso") == "subito"]
    alte = [n for n in da_dire if n["importanza"] == "alta"]
    medie = [n for n in da_dire if n["importanza"] == "media"]
    forti = alte or medie
    nuove = da_dire   # «e altre N novita'» conta solo queste

    if semaforo == "adesso" and semaforo != prima:
        prima_riga = "PS6 – PREORDINA ADESSO"
        corpo = (motivo or "I preordini sembrano aperti.") + "\nApri la pagina e controlla i negozi."
        return prima_riga, corpo, "urgent", (forti[0]["url"] if forti else pagina), "rotating_light"

    # Primo avvistamento in un negozio: va detto subito, ma dicendo anche che
    # potrebbe essere un abbaglio. Viene prima del messaggio generico di cambio
    # semaforo, altrimenti l'avvertenza si perderebbe.
    if avvistamento:
        return ("PS6: controlla i negozi", (motivo or "") +
                "\nE' il primo avvistamento e puo' essere un falso allarme: "
                "se e' vero te lo confermo al prossimo controllo.",
                "high", pagina, "warning")

    if semaforo != prima:
        nomi = {"preparati": "Preparati al preordine", "chiusi": "Preordini esauriti",
                "non-ancora": "falso allarme rientrato"}
        rientro = semaforo == "non-ancora"
        return ("PS6: " + nomi.get(semaforo, semaforo),
                (motivo or "") + "\n" + cosa_fare(semaforo, {}),
                "default" if rientro else "high",
                pagina if rientro else (forti[0]["url"] if forti else pagina),
                "white_check_mark" if rientro else "warning")

    if alte:
        n = alte[0]
        resto = f"\n(e altre {len(nuove) - 1} novita')" if len(nuove) > 1 else ""
        return ("PS6: " + pulisci(n["titolo"], 90),
                (n["riassunto"] or n["fonte"]) + resto, "high", n["url"], "satellite")

    if medie:
        n = medie[0]
        resto = f"\n(e altre {len(nuove) - 1} novita')" if len(nuove) > 1 else ""
        return ("PS6: " + pulisci(n["titolo"], 90),
                (n["riassunto"] or n["fonte"]) + resto, "default", n["url"], "satellite")

    return "", "", "", "", ""


ORDINE_IMP = {"alta": 0, "media": 1, "bassa": 2}


def componi_tema(voci, prefisso, priorita, tag, gia_detto=()):
    """Notifica subito per i giochi del mese o per i grandi saldi: la notizia piu'
    forte, e quante altre ne parlano.

    gia_detto: se il titolo nomina gia' il tema, il prefisso non si aggiunge,
    altrimenti si legge «PS Plus: PS Plus gennaio...».
    """
    n = sorted(voci, key=lambda x: ORDINE_IMP.get(x["importanza"], 3))[0]
    titolo = pulisci(n["titolo"], 80)
    if not contiene(titolo, gia_detto):
        titolo = prefisso + titolo
    resto = f"\n(ne parlano altre {len(voci) - 1})" if len(voci) > 1 else ""
    return (titolo, (n["riassunto"] or n["fonte"]) + resto, priorita, n["url"], tag)


def in_pausa(stato, chiave, giorni, ora):
    """Vero se l'ultimo avviso di questo tipo e' piu' recente di «giorni»."""
    try:
        quando = datetime.fromisoformat(stato.get(chiave) or "")
        return (ora - quando) < timedelta(days=giorni)
    except (ValueError, TypeError):
        return False


TITOLI_RIASSUNTO = {
    "plus": "PS Plus",
    "sconti": "Sconti PS Store",
    "giochi": "Uscite e giochi",
    "chip": "Caro chip",
    "ps6": "PS6",
    "preordini": "Preordini",
}


def riassunto_serale(notizie, stato, ora):
    """Il messaggio della sera: tutto quello che non e' stato detto subito.

    Parte una volta al giorno, alla prima esecuzione dopo le 18:30. Se una sera
    nessun controllo cade nella finestra, niente si perde: la sera dopo il
    riassunto raccoglie anche il giorno prima (fino a tre giorni indietro).
    Se non c'e' niente da dire, non manda niente.
    Restituisce (titolo, corpo, quante) oppure None.
    """
    if (ora.hour, ora.minute) < SERA_DALLE:
        return None
    oggi = ora.strftime("%Y-%m-%d")
    if str(stato.get("ultimoRiassunto") or "")[:10] == oggi:
        return None

    dal = ora - timedelta(hours=24)
    try:
        dal = max(datetime.fromisoformat(stato["ultimoRiassunto"]), ora - timedelta(days=3))
    except (KeyError, TypeError, ValueError):
        pass

    voci = []
    for n in notizie:
        if n.get("avviso") != "sera":
            continue
        try:
            if datetime.fromisoformat(n.get("trovata") or "") > dal:
                voci.append(n)
        except (ValueError, TypeError):   # TypeError: una data senza fuso orario
            continue

    stato["ultimoRiassunto"] = iso(ora)
    if not voci:
        stato["riassuntoEsito"] = f"nessuna novità da riassumere ({ora:%d/%m alle %H:%M})"
        return None

    righe = []
    for tema in TITOLI_RIASSUNTO:
        gruppo = sorted((n for n in voci if n.get("tema") == tema),
                        key=lambda x: ORDINE_IMP.get(x["importanza"], 3))
        if not gruppo:
            continue
        righe.append(f"{TITOLI_RIASSUNTO[tema]} ({len(gruppo)})")
        quante_righe = 5 if tema == "giochi" else 3     # le uscite sono le piu' numerose
        for n in gruppo[:quante_righe]:
            righe.append("· " + pulisci(n["titolo"], 78))
        if len(gruppo) > quante_righe:
            righe.append(f"  …e altre {len(gruppo) - quante_righe} nella pagina")
    return f"PlayStation oggi: {len(voci)} novità", "\n".join(righe), len(voci)


# ----------------------------------------------------------------------------
# Lettura e scrittura dei file
# ----------------------------------------------------------------------------

def carica(percorso, difetto):
    try:
        with open(percorso, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return difetto


def salva(percorso, roba):
    os.makedirs(os.path.dirname(percorso), exist_ok=True)
    tmp = percorso + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(roba, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, percorso)


# ----------------------------------------------------------------------------
# Il controllo
# ----------------------------------------------------------------------------

def main():
    dati = carica(FILE_DATI, {})
    stato = dati.get("stato") or {}
    vecchie = dati.get("notizie") or []
    visti = set(carica(FILE_VISTI, {}).get("chiavi") or [])

    # le chiavi di quello che e' gia' in pagina contano come viste
    for n in vecchie:
        visti.add(chiave_url(n.get("url")))

    # titoli recenti, per riconoscere la stessa notizia ripresa da un altro sito
    limite = (adesso() - timedelta(days=10)).strftime("%Y-%m-%d")
    titoli_recenti = [parole_chiave(n.get("titolo")) for n in vecchie
                      if str(n.get("data", "")) >= limite]

    nuove, fonti_stato = [], []

    for fonte in FONTI:
        voci, errore = leggi_feed(fonte["url"])
        if voci is None:
            fonti_stato.append({"nome": fonte["nome"], "stato": "non raggiungibile: " + errore})
            print(f"[fonte] {fonte['nome']}: FERMA ({errore})")
            continue
        aggiunte, scartate = 0, 0
        for voce in voci[:60]:
            n = notizia_da_voce(voce, fonte)
            if not n:
                continue
            if any(d in (n["url"] + " " + n["fonte"]).lower() for d in DOMINI_NO):
                continue
            if fonte.get("solo_se_pertinente", True) and not pertinente(n):
                continue
            if fonte.get("solo_ps6") and not parla_di_ps6(n["titolo"] + " " + n["riassunto"]):
                continue
            k = chiave_url(n["url"])
            if k in visti:
                continue
            tok = parole_chiave(n["titolo"])
            if e_doppione(n["titolo"], n["titolo"] + " " + n["riassunto"], tok, titoli_recenti):
                visti.add(k)
                continue
            classifica(n)
            # Dopo il primo controllo vero: «bassa» ormai vuol dire «sito che non
            # conosciamo», e sono quasi sempre aggregatori che riscrivono notizie
            # altrui. Riempivano la pagina di nulla, quindi restano fuori. Fanno
            # eccezione i preordini PS6: li' conta la velocita', non chi lo scrive
            # (restano visibili in pagina, ma non possono muovere il semaforo).
            if n["importanza"] == "bassa" and n["tema"] != "preordini":
                visti.add(k)
                scartate += 1
                continue
            n.pop("solo_se_pertinente", None)
            visti.add(k)
            titoli_recenti.append(tok)
            nuove.append(n)
            aggiunte += 1
        riga = (f"{len(voci)} voci, {aggiunte} nuove"
                + (f", {scartate} da siti sconosciuti" if scartate else "")) if voci else "nessuna voce"
        fonti_stato.append({"nome": fonte["nome"], "stato": riga})
        print(f"[fonte] {fonte['nome']}: {riga}")

    sentinelle = guarda_sentinelle()
    for s in sentinelle:
        print(f"[negozio] {s['nome']}: {s['stato']}")

    semaforo, prima, motivo, avvistamento = aggiorna_semaforo(stato, nuove, sentinelle)

    # --- aggiorna lo stato della pagina ---
    stato["preordine"] = semaforo
    stato["cosaFare"] = cosa_fare(semaforo, stato)
    stato["ultimoControllo"] = iso()
    stato["ogniMinuti"] = int(os.environ.get("OGNI_MINUTI", "30"))
    stato["fonti"] = fonti_stato

    # Chi ha fatto partire questo controllo, e il registro degli ultimi: cosi' la
    # pagina puo' dire «nelle ultime 24 ore: 47 controlli, 45 dalla sveglia», e si
    # vede a colpo d'occhio se la sveglia di Google sta lavorando.
    origine = (os.environ.get("ORIGINE") or "").strip() or "locale"
    stato["origine"] = origine
    registro = [r for r in (stato.get("registro") or []) if isinstance(r, dict)]
    registro.append({"quando": stato["ultimoControllo"], "origine": origine})
    stato["registro"] = registro[-150:]
    stato["sentinelle"] = sentinelle
    if nuove:
        forte = sorted(nuove, key=lambda n: {"alta": 0, "media": 1, "bassa": 2}[n["importanza"]])[0]
        stato["novita"] = pulisci(forte["titolo"], 160)
    elif not stato.get("novita"):
        stato["novita"] = "Nessuna novita' importante."

    # i negozi tengono lo stato visto dalle sentinelle
    negozi = stato.get("negozi") or []
    per_nome = {s["nome"]: s for s in sentinelle}
    for neg in negozi:
        s = per_nome.get(neg.get("nome"))
        if s:
            neg["stato"] = ("PS6 disponibile: controlla" if s["trovato"]
                            else ("Nessun preordine" if s["stato"] == "nessun segnale" else s["stato"]))
    stato["negozi"] = negozi

    tutte = (nuove + vecchie)
    tutte.sort(key=lambda n: (str(n.get("data", "")), str(n.get("trovata", ""))), reverse=True)
    dati["stato"] = stato
    dati["notizie"] = tutte[:MAX_NOTIZIE]
    dati["generato"] = iso()
    if REPO:
        dati["repo"] = f"https://github.com/{REPO}"
        dati["pagina"] = indirizzo_pagina()

    # --- notifiche (prima di salvare, cosi' l'esito finisce nella pagina) ---
    # Toccando una notifica si apre l'articolo o il Radar, mai il codice su GitHub.
    pagina = dati.get("pagina") or indirizzo_pagina()
    ora = adesso()
    esiti = []

    def manda(titolo, corpo, prio, click, tag):
        esito = str(manda_notifica(titolo, corpo, prio, click or pagina, tag))
        esiti.append(f"{esito} — «{pulisci(titolo, 70)}»")
        return esito.startswith("inviata")

    # 1. PS6: come sempre, subito
    titolo, corpo, prio, click, tag = componi(nuove, semaforo, prima, motivo, pagina, avvistamento)
    if titolo:
        manda(titolo, corpo, prio, click, tag)

    # 2. i giochi del mese PS Plus: subito, ma una volta per mese.
    #    Se sono in pausa, o se la notifica non parte, finiscono nel riassunto della
    #    sera: cosi' non si perdono mai.
    voci = [n for n in nuove if n.get("tema") == "plus" and n.get("avviso") == "subito"]
    if voci:
        if in_pausa(stato, "ultimoAvvisoPlus", PAUSA_PLUS, ora):
            print(f"[plus] gia' avvisato da meno di {PAUSA_PLUS} giorni: va nel riassunto")
            inviata = False
        else:
            inviata = manda(*componi_tema(voci, "PS Plus: ", "high", "gift", P_PLUS))
            if inviata:
                stato["ultimoAvvisoPlus"] = iso(ora)
        if not inviata:
            for n in voci:
                n["avviso"] = "sera"

    # 3. i grandi saldi: subito, ma una volta per SALDO. La pausa vale per quel
    #    saldo: i The Game Awards non zittiscono i saldi di fine anno. Gli articoli
    #    sui saldi senza un nome («ultimi giorni dei saldi») stanno zitti se un
    #    qualunque saldo e' stato appena avvisato: parlano quasi sempre di quello.
    voci = [n for n in nuove if n.get("tema") == "sconti" and n.get("avviso") == "subito"]
    avvisati = {k: v for k, v in (stato.get("saldiAvvisati") or {}).items()
                if in_pausa({k: v}, k, PAUSA_SALDI, ora)}          # dimentica i vecchi
    gruppi = {}
    for n in voci:
        gruppi.setdefault(evento_saldi(n["titolo"] + " " + n["riassunto"]), []).append(n)
    for evento, gruppo in gruppi.items():
        zitto = evento in avvisati or (evento == "generico" and bool(avvisati))
        if zitto:
            print(f"[sconti] saldo «{evento}» gia' avvisato: va nel riassunto")
            inviata = False
        else:
            inviata = manda(*componi_tema(gruppo, "PS Store: ", "default", "moneybag", P_STORE))
            if inviata:
                avvisati[evento] = iso(ora)
        if not inviata:
            for n in gruppo:
                n["avviso"] = "sera"
    stato["saldiAvvisati"] = avvisati
    stato.pop("ultimoAvvisoSaldi", None)

    # 4. il riassunto della sera: tutto il resto, in un solo messaggio
    r = riassunto_serale(nuove + vecchie, stato, ora)
    if r:
        t_r, c_r, quante = r
        inviato = manda(t_r, c_r, "default", pagina, "video_game")
        stato["riassuntoEsito"] = (f"{'inviato' if inviato else 'NON inviato'} il "
                                   f"{ora:%d/%m alle %H:%M}, con {quante} novità")
    elif not stato.get("riassuntoEsito"):
        stato["riassuntoEsito"] = "il primo partirà stasera dopo le 18:30"

    if esiti:
        stato["ultimaNotifica"] = " · ".join(esiti)
    else:
        print("[esito] Niente da avvisare subito.")
        stato["ultimaNotifica"] = "nessuna: niente di importante da dire"

    # Notifica di prova: serve solo a controllare che il telefono suoni ancora.
    # Si accende dal pulsante «Run workflow», spuntando la casella.
    if (os.environ.get("PROVA") or "").strip().lower() in ("1", "true", "si", "yes", "on"):
        esito = manda_notifica(
            "PS6: prova riuscita",
            "Se leggi questo, le notifiche funzionano.\n"
            f"Controllo delle {stato['ultimoControllo'][11:16]}: "
            f"{len(nuove)} notizie nuove, {len(dati['notizie'])} in pagina.",
            "default", pagina, "white_check_mark")
        # si AGGIUNGE all'elenco, non lo sostituisce: il 9 dicembre la prova aveva
        # cancellato dal registro l'avviso vero «controlla i negozi» partito insieme
        prova = f"{esito} — notifica di prova"
        vere = stato.get("ultimaNotifica", "")
        stato["ultimaNotifica"] = prova if vere.startswith("nessuna") else f"{vere} · {prova}"

    salva(FILE_DATI, dati)
    salva(FILE_VISTI, {"chiavi": sorted(visti)[-MAX_VISTI:]})

    print(f"[esito] {len(nuove)} notizie nuove, semaforo «{semaforo}», "
          f"{len(dati['notizie'])} in pagina.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        # Un controllo che va male non deve far fallire il programma orario:
        # meglio saltare un giro che spegnere il radar.
        print(f"[errore] {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(0)
