#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Collaudo del Radar PS6, senza rete: si danno notizie finte e si guarda cosa decide.

Si lancia con:  python3 collaudo.py
Non tocca mai docs/dati.json: lavora su copie usa-e-getta in /tmp.
"""
import json, os, shutil, sys, time
from datetime import datetime, timedelta

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
import radar

# Il collaudo lavora su copie usa-e-getta. Prima scriveva sul docs/dati.json vero
# e lo lasciava nello stato dell'ultimo giro di prova: una volta ha cancellato una
# pulizia appena fatta, e un'altra ha messo il semaforo su «adesso» nei dati veri.
os.makedirs("/tmp/claude-0", exist_ok=True)
radar.FILE_DATI = "/tmp/claude-0/collaudo_dati.json"
radar.FILE_VISTI = "/tmp/claude-0/collaudo_visti.json"

# Seme FISSO del collaudo. Deve restare separato dai dati veri: quando lo copiavo
# dalla pagina viva, un giro di prova che accendeva il semaforo finiva nel seme e
# da li' in poi i collaudi partivano gia' a «adesso», fallendo senza motivo.
SEME = os.path.join(QUI, "seme_collaudo.json")
ESITI = []

# Ogni giro ha un'ora finta. Di mattina per difetto: se il collaudo girasse davvero
# di sera, il riassunto serale partirebbe in mezzo alle prove sulla PS6.
OGGI = datetime.now(radar.ROMA).replace(hour=10, minute=0, second=0, microsecond=0)
def alle(ore, minuti=0, giorni=0):
    return OGGI.replace(hour=ore, minute=minuti) + timedelta(days=giorni)


def voce(titolo, url, giorni=0, riassunto="", editore=""):
    t = time.gmtime(time.time() - giorni * 86400)
    v = {"title": titolo, "link": url, "summary": riassunto, "published_parsed": t}
    if editore:
        v["source"] = {"title": editore}
    return v


def giro(nome, per_fonte, sentinelle_trovano=(), azzera=False, ora=None, sentinelle_comprano=()):
    """Fa partire un controllo con delle notizie finte e restituisce cosa e' cambiato.

    sentinelle_trovano:  negozi in cui compare la scritta PS6
    sentinelle_comprano: negozi in cui accanto c'e' anche il pulsante «Preordina»
    """
    if azzera:
        shutil.copy(SEME, radar.FILE_DATI)
        if os.path.exists(radar.FILE_VISTI):
            os.remove(radar.FILE_VISTI)

    quando = ora or alle(10)
    radar.adesso = lambda: quando
    radar.leggi_feed = lambda url: (per_fonte.get(url, []), "")
    radar.guarda_sentinelle = lambda: [
        {"nome": s["nome"], "url": s["url"],
         "trovato": s["nome"] in sentinelle_trovano or s["nome"] in sentinelle_comprano,
         "compra": s["nome"] in sentinelle_comprano,
         "stato": "PS6 compare nella pagina" if s["nome"] in sentinelle_trovano else "nessun segnale"}
        for s in radar.SENTINELLE]

    avvisi = []
    def finta_notifica(t, c, p="default", k="", g=""):
        avvisi.append((p, t, c))
        return "inviata"
    radar.manda_notifica = finta_notifica

    prima = json.load(open(radar.FILE_DATI, encoding="utf-8"))
    radar.main()
    dopo = json.load(open(radar.FILE_DATI, encoding="utf-8"))

    nuove = [n for n in dopo["notizie"]
             if n["url"] not in {x["url"] for x in prima["notizie"]}]
    print(f"\n{'='*78}\n{nome}   [ore {quando:%d/%m %H:%M}]\n{'='*78}")
    print(f"semaforo: {prima['stato']['preordine']} -> {dopo['stato']['preordine']}"
          f"   |   fase: {prima['stato']['fase']} -> {dopo['stato']['fase']}")
    print(f"notizie nuove accettate: {len(nuove)}")
    for n in nuove:
        print(f"   · [{n['tema']:9}] [{n['importanza']:5}] [{n.get('avviso','?'):6}] {n['titolo'][:56]}")
    if avvisi:
        for p, t, c in avvisi:
            print(f"NOTIFICA ({p}): {t}\n          {c.replace(chr(10), chr(10) + '          ')}")
    else:
        print("NOTIFICA: nessuna")
    return dopo, nuove, avvisi


def controlla(descrizione, condizione):
    ESITI.append((descrizione, bool(condizione)))
    print(("  OK   " if condizione else "  NO   ") + descrizione)


def per_url(notizie, pezzo):
    return next((n for n in notizie if pezzo in n["url"]), None)


U = {f["nome"]: f["url"] for f in radar.FONTI}

# ============================================================================
#  PRIMA PARTE: PS6 — tutto quello che c'era prima deve funzionare come prima
# ============================================================================

# ---------------------------------------------------------------- giro 1
# Giornata normale: un annuncio ufficiale, la stessa notizia ripresa da 3 siti,
# una notizia sul caro chip, un gioco Sony e un frigorifero che non deve entrare.
g1 = {
    U["PlayStation Blog"]: [
        voce("A Look at the Future of PlayStation", "https://blog.playstation.com/2026/12/07/future-of-playstation/",
             0, "Sony shares the first details of the next PlayStation console."),
        voce("Astro Bot update out now", "https://blog.playstation.com/2026/12/07/astro-bot-update/",
             0, "A new level for Astro Bot."),                     # blog inglese: solo PS6
    ],
    U["PlayStation Blog Italia"]: [
        voce("Astro Bot: il nuovo livello è disponibile da oggi", "https://blog.it.playstation.com/2026/12/07/astro-bot-livello/",
             0, "Un nuovo livello per Astro Bot."),
    ],
    U["Google News (PS6, italiano)"]: [
        voce("Sony svela il futuro di PlayStation: PS6 è ufficiale - Multiplayer.it",
             "https://multiplayer.it/notizie/ps6-ufficiale-sony.html", 0,
             "Sony ha confermato di essere al lavoro sulla prossima console.", "Multiplayer.it"),
        voce("PS6 è ufficiale: Sony svela il futuro di PlayStation - Everyeye",
             "https://www.everyeye.it/notizie/ps6-ufficiale-futuro-playstation.html", 0,
             "Arriva la conferma da Sony.", "Everyeye"),                            # doppione
        voce("Sony conferma il futuro di PlayStation, PS6 ufficiale - SpazioGames",
             "https://www.spaziogames.it/ps6-ufficiale-sony-conferma/", 0,
             "La conferma ufficiale.", "SpazioGames"),                              # doppione
    ],
    U["Google News (caro chip, italiano)"]: [
        voce("DRAM: i prezzi salgono ancora, console a rischio aumento - HDblog",
             "https://www.hdblog.it/dram-prezzi-console-2026/", 1,
             "I prezzi della DRAM continuano a salire e le console potrebbero costare di più.", "HDblog"),
        voce("Nuovo frigorifero smart: prezzi delle memorie in calo - Sconti.com",
             "https://sconti.com/frigorifero-smart-offerta/", 1,
             "Offerta sul frigorifero.", "Sconti.com"),                             # non pertinente
    ],
}
d1, n1, a1 = giro("GIRO 1 — giornata normale, con doppioni e rumore", g1, azzera=True)
print()
controlla("l'annuncio sul blog Sony entra ANCHE SE non dice mai «PS6»",
          any("blog.playstation.com/2026/12/07/future" in n["url"] for n in n1))
controlla("quell'annuncio e' marcato «ufficiale» e «alta»",
          any("future-of-playstation" in n["url"] and n["tag"] == "ufficiale"
              and n["importanza"] == "alta" for n in n1))
controlla("la stessa notizia ripresa da 3 siti italiani entra una volta sola",
          sum(1 for n in n1 if n["url"] in (
              "https://multiplayer.it/notizie/ps6-ufficiale-sony.html",
              "https://www.everyeye.it/notizie/ps6-ufficiale-futuro-playstation.html",
              "https://www.spaziogames.it/ps6-ufficiale-sony-conferma/")) == 1)
controlla("dal blog INGLESE entra solo PS6: l'Astro Bot inglese resta fuori",
          per_url(n1, "astro-bot-update") is None)
astro = per_url(n1, "astro-bot-livello")
controlla("Astro Bot entra, ma come GIOCO e non come notizia PS6",
          astro and astro["tema"] == "giochi")
controlla("Astro Bot va nel riassunto della sera, non avvisa subito",
          astro and astro["avviso"] == "sera")
controlla("il frigorifero non entra (non parla di console)",
          not any("frigorifero" in n["titolo"].lower() for n in n1))
dram = per_url(n1, "dram-prezzi")
controlla("la notizia sulla DRAM entra nel tema «chip»", dram and dram["tema"] == "chip")
controlla("e va nel riassunto della sera (prima avvisava subito)", dram and dram["avviso"] == "sera")
controlla("arriva una notifica PS6 di priorita' alta", a1 and a1[0][0] in ("high", "urgent")
          and a1[0][1].startswith("PS6"))
controlla("ed e' l'UNICA notifica: il gioco e la DRAM non avvisano subito", len(a1) == 1)
controlla("la fase sale da 1 a 2 (annunciata)", d1["stato"]["fase"] >= 2)

# ---------------------------------------------------------------- giro 2
d2, n2, a2 = giro("GIRO 2 — le stesse notizie una seconda volta", g1)
print()
controlla("nessuna notizia nuova al secondo passaggio", len(n2) == 0)
controlla("nessuna notifica al secondo passaggio", len(a2) == 0)
controlla("le notizie di prima sono ancora in pagina", len(d2["notizie"]) == len(d1["notizie"]))
reg = d2["stato"].get("registro") or []
controlla("ogni controllo finisce nel registro (per contare quelli delle ultime 24 ore)",
          len(reg) >= 2 and reg[-1]["quando"] == d2["stato"]["ultimoControllo"])
controlla("e il registro dice chi l'ha fatto partire", reg and reg[-1]["origine"] == "locale")
os.environ["ORIGINE"] = "sveglia"
d2s, _, _ = giro("GIRO 2s — lo stesso controllo, fatto partire dalla sveglia di Google", {}, ora=alle(10, 30))
del os.environ["ORIGINE"]
print()
controlla("un controllo della sveglia risulta «sveglia»", d2s["stato"].get("origine") == "sveglia")

# ---------------------------------------------------------------- giro 3
g3 = {U["Google News (preordini, italiano)"]: [
    voce("PS6: i preordini apriranno il 4 marzo alle 23:00 - Multiplayer.it",
         "https://multiplayer.it/notizie/ps6-preordini-4-marzo.html", 0,
         "Sony ha comunicato la data di apertura dei preordini su PlayStation Direct.", "Multiplayer.it")]}
d3, n3, a3 = giro("GIRO 3 — annunciata la data dei preordini", g3)
print()
controlla("il semaforo passa a «preparati»", d3["stato"]["preordine"] == "preparati")
controlla("la notifica e' di priorita' alta", a3 and a3[0][0] == "high")
controlla("il testo del semaforo dice di preparare account e carta",
          "account" in d3["stato"]["cosaFare"].lower())

# ---------------------------------------------------------------- giro 4
d4, n4, a4 = giro("GIRO 4 — giornata muta dopo il giallo", {})
print()
controlla("il semaforo resta «preparati», non torna a «non-ancora»",
          d4["stato"]["preordine"] == "preparati")
controlla("nessuna notifica in una giornata muta", len(a4) == 0)

# ---------------------------------------------------------------- giro 5
g5 = {U["Google News (preordini, inglese)"]: [
    voce("PS6 preorders are live now at PlayStation Direct - VGC",
         "https://www.videogameschronicle.com/news/ps6-preorders-live/", 0,
         "Preorders for PlayStation 6 have opened.", "VGC")]}
d5, n5, a5 = giro("GIRO 5 — preordini aperti", g5)
print()
controlla("il semaforo passa a «adesso»", d5["stato"]["preordine"] == "adesso")
controlla("la notifica e' «urgent»", a5 and a5[0][0] == "urgent")
controlla("il titolo della notifica grida PREORDINA ADESSO",
          a5 and "PREORDINA ADESSO" in a5[0][1])
controlla("la fase arriva a 4 (preordini)", d5["stato"]["fase"] >= 4)

# ---------------------------------------------------------------- giri 6-8
PSD = "PlayStation Direct"
d6, n6, a6 = giro("GIRO 6 — PRIMO avvistamento con pulsante «Preordina»: potrebbe essere un abbaglio",
                  {}, sentinelle_comprano=(PSD,), azzera=True)
print()
controlla("al primo avvistamento NON grida «adesso»", d6["stato"]["preordine"] != "adesso")
controlla("passa al giallo «preparati»", d6["stato"]["preordine"] == "preparati")
controlla("avvisa comunque subito, senza aspettare", bool(a6))
controlla("il messaggio nomina il negozio", a6 and "PlayStation Direct" in a6[0][2])
controlla("il messaggio avverte che puo' essere un falso allarme",
          a6 and "falso allarme" in a6[0][2])

d7, n7, a7 = giro("GIRO 7 — SECONDO avvistamento di fila con «Preordina»: stavolta e' vero", {},
                  sentinelle_comprano=(PSD,))
print()
controlla("alla seconda conferma passa a «adesso»", d7["stato"]["preordine"] == "adesso")
controlla("la notifica e' «urgent»", a7 and a7[0][0] == "urgent")
controlla("il motivo dice che e' confermato due volte", a7 and "due volte" in a7[0][2])

d8, n8, a8 = giro("GIRO 8 — il negozio non mostra piu' niente", {})
print()
controlla("il semaforo non torna indietro da solo", d8["stato"]["preordine"] == "adesso")
controlla("il contatore delle conferme si azzera",
          d8["stato"].get("confermeNegozi", {}).get(PSD) == 0)
controlla("Amazon non e' piu' tra i negozi sorvegliati",
          not any(s["nome"] == "Amazon.it" for s in radar.SENTINELLE))

# ------------------------------------------------- il falso giallo del 9 dicembre
d8a, _, a8a = giro("GIRO 8a — PS6 nella pagina del negozio, ma SENZA pulsante di preordine",
                   {}, sentinelle_trovano=(PSD,), azzera=True)
d8b, _, a8b = giro("GIRO 8b — di nuovo, mezz'ora dopo, sempre senza pulsante", {},
                   sentinelle_trovano=(PSD,), ora=alle(10, 30))
print()
controlla("senza pulsante di preordine NON arriva mai al rosso, nemmeno alla seconda volta",
          d8b["stato"]["preordine"] == "preparati")
controlla("e non avvisa due volte per lo stesso avvistamento", len(a8b) == 0)
controlla("l'avvistamento ripetuto fa ripartire il conto delle 48 ore",
          str(d8b["stato"].get("gialloDaAvvistamento", {}).get("quando", "")).startswith(
              alle(10, 30).isoformat()[:16]))

d8c, _, a8c = giro("GIRO 8c — 30 ore dopo: niente piu' avvistamenti", {}, ora=alle(16, giorni=1))
print()
controlla("prima delle 48 ore il giallo resta acceso", d8c["stato"]["preordine"] == "preparati")

d8d, _, a8d = giro("GIRO 8d — 50 ore dopo: niente piu' avvistamenti, nessuna notizia", {},
                   ora=alle(12, giorni=2))
print()
controlla("dopo 48 ore il giallo da solo avvistamento SI SPEGNE", d8d["stato"]["preordine"] == "non-ancora")
controlla("e la fase torna a 1", d8d["stato"]["fase"] == 1)
controlla("e te lo dice: «falso allarme rientrato»", a8d and "falso allarme rientrato" in a8d[0][1])
controlla("senza allarmismi (priorita' normale)", a8d and a8d[0][0] == "default")

g8e = {U["Google News (preordini, italiano)"]: [
    voce("PS6: i preordini apriranno il 4 marzo alle 23:00 - Multiplayer.it",
         "https://multiplayer.it/notizie/ps6-preordini-4-marzo-bis.html", 0,
         "Sony ha comunicato la data di apertura dei preordini.", "Multiplayer.it")]}
d8e, _, _ = giro("GIRO 8e — giallo acceso da una NOTIZIA vera", g8e, azzera=True)
d8f, _, a8f = giro("GIRO 8f — tre giorni dopo, nessuna novita'", {}, ora=alle(10, giorni=3))
print()
controlla("un giallo acceso da una notizia NON si spegne da solo",
          d8f["stato"]["preordine"] == "preparati")

print(f"\n{'='*78}\nIL PULSANTE DI PREORDINE: QUANDO CONTA?\n{'='*78}")
P = radar.piatto
controlla("«PlayStation 6 — Preordina ora» conta",
          radar.si_puo_comprare(P("PlayStation 6 Console Digital Edition — Preordina ora — 699,99 €")))
controlla("un banner «PS6 in arrivo» accanto a una PS5 con «Aggiungi al carrello» NON conta",
          not radar.si_puo_comprare(P("PS6 in arrivo: scopri di più. PS5 Pro 799,99 € Aggiungi al carrello")))
controlla("«Preordina» lontano dalla PS6 NON conta",
          not radar.si_puo_comprare(P("PlayStation 6 in arrivo. " + "x " * 120 + "Preordina Ghost of Yotei 2")))

# --------------------------------------------------- il difetto dell'8 dicembre
print(f"\n{'='*78}\nIL FALSO ALLARME DELL'8 DICEMBRE PUO' RIPETERSI?\n{'='*78}")
import re as _re
def vede_ps6(html):
    t = radar.testo_visibile(html)
    return any(_re.search(p, t) for p in radar.P_SENTINELLA)

controlla("«ps6» dentro uno <script> NON fa scattare l'allarme",
          not vede_ps6('<html><head><script>var a="x7ps6qz";b.ps6_tracking=1;</script>'
                       '<style>.ps6-grid{color:red}</style></head>'
                       '<body><h1>PlayStation 5</h1><p>playstation</p></body></html>'))
controlla("«ps6» dentro un attributo NON fa scattare l'allarme",
          not vede_ps6('<body><div class="ps6" data-id="ps6-123"><p>playstation 5</p></div></body>'))
controlla("«ps6» attaccato ad altre lettere NON conta (xps6y)",
          not vede_ps6('<body><p>modello xps6y playstation</p></body>'))
controlla("«PlayStation 6» nel testo visibile SI'",
          vede_ps6('<body><h2>PlayStation 6 Console</h2><p>playstation</p></body>'))
controlla("«PS6» come parola intera nel testo visibile SI'",
          vede_ps6('<body><h2>Preordina PS6 oggi</h2></body>'))

# ============================================================================
#  SECONDA PARTE: giochi, sconti e PS Plus (aggiunti l'11 dicembre 2026)
# ============================================================================

# ---------------------------------------------------------------- giro 9
# Il difetto nascosto trovato allargando il radar: i preordini di un GIOCO, e un
# State of Play senza PS6, non devono toccare il semaforo dei preordini PS6.
g9 = {U["PlayStation Blog Italia"]: [
    voce("I preordini di Saros sono aperti", "https://blog.it.playstation.com/2026/12/11/saros-preordini/",
         0, "Preordina Saros da oggi su PlayStation Store."),
    voce("Lo State of Play torna giovedì", "https://blog.it.playstation.com/2026/12/11/state-of-play/",
         0, "Sintonizzatevi per 40 minuti di annunci."),
]}
d9, n9, a9 = giro("GIRO 9 — preordini di un GIOCO e uno State of Play senza PS6", g9, azzera=True)
print()
controlla("i preordini di Saros NON accendono il semaforo PS6",
          d9["stato"]["preordine"] == "non-ancora")
controlla("lo State of Play senza PS6 NON accende il giallo",
          d9["stato"]["preordine"] == "non-ancora")
saros = per_url(n9, "saros")
controlla("Saros entra come gioco, non come preordine PS6", saros and saros["tema"] == "giochi")
controlla("nessuna notifica subito: vanno tutte e due nel riassunto", len(a9) == 0)
controlla("la fase PS6 resta a 1", d9["stato"]["fase"] == 1)

# ---------------------------------------------------------------- giro 10
g10 = {U["Google News (PS Plus, giochi del mese)"]: [
    voce("PS Plus gennaio 2027: ecco i giochi gratis del mese - Everyeye.it",
         "https://www.everyeye.it/notizie/ps-plus-gennaio-2027-giochi-gratis.html", 0, "", "Everyeye.it"),
    voce("PlayStation Plus Essential: ecco i giochi di gennaio - Multiplayer.it",
         "https://multiplayer.it/notizie/playstation-plus-essential-gennaio.html", 0, "", "Multiplayer.it"),
]}
d10, n10, a10 = giro("GIRO 10 — annunciati i giochi del mese PS Plus", g10)
print()
controlla("arriva UNA notifica, anche se ne parlano due siti", len(a10) == 1)
controlla("e' una notifica PS Plus di priorita' alta",
          a10 and radar.contiene(a10[0][1], radar.P_PLUS) and a10[0][0] == "high")
controlla("senza il doppione «PS Plus: PS Plus ...» nel titolo",
          a10 and not a10[0][1].lower().startswith("ps plus: ps plus"))
t_senza = radar.componi_tema(
    [{"titolo": "I giochi gratis di gennaio", "riassunto": "", "fonte": "x", "url": "https://x",
      "importanza": "alta"}], "PS Plus: ", "high", "gift", radar.P_PLUS)[0]
controlla("se il titolo NON nomina PS Plus, il prefisso c'e'",
          t_senza == "PS Plus: I giochi gratis di gennaio")
controlla("dice che ne parlano anche altri", a10 and "altre 1" in a10[0][2])
controlla("si ricorda di aver avvisato (per la pausa)", bool(d10["stato"].get("ultimoAvvisoPlus")))

# ---------------------------------------------------------------- giro 11
g11 = {U["Google News (PS Plus, giochi del mese)"]: [
    voce("I giochi PS Plus di gennaio sono disponibili da oggi - SpazioGames",
         "https://www.spaziogames.it/ps-plus-gennaio-disponibili/", 0, "", "SpazioGames")]}
d11, n11, a11 = giro("GIRO 11 — due giorni dopo: i giochi del mese sono disponibili", g11,
                     ora=alle(10, giorni=2))
print()
controlla("NIENTE notifica subito: e' lo stesso evento, siamo nella pausa di 20 giorni",
          len(a11) == 0)
disp = per_url(n11, "disponibili")
controlla("la notizia non si perde: finisce nel riassunto della sera",
          disp and disp["avviso"] == "sera")

# ---------------------------------------------------------------- giro 12
g12 = {U["Google News (PS Plus Extra e Premium)"]: [
    voce("PS Plus Extra e Premium: i giochi di gennaio 2027 - Everyeye.it",
         "https://www.everyeye.it/notizie/ps-plus-extra-premium-gennaio-2027.html", 0, "", "Everyeye.it")]}
d12, n12, a12 = giro("GIRO 12 — il catalogo Extra e Premium", g12, ora=alle(10, giorni=2))
print()
ext = per_url(n12, "extra-premium")
controlla("Extra e Premium entra nel tema PS Plus", ext and ext["tema"] == "plus")
controlla("ma va nel riassunto della sera, non subito", ext and ext["avviso"] == "sera")
controlla("nessuna notifica subito", len(a12) == 0)

# ---------------------------------------------------------------- giro 13
g13 = {U["Google News (sconti PS Store)"]: [
    voce("PlayStation Store, al via i Saldi di Natale: fino al 75% di sconto - Everyeye.it",
         "https://www.everyeye.it/notizie/playstation-store-saldi-natale.html", 0, "", "Everyeye.it"),
    voce("Saldi di Natale PS Store: i 10 migliori affari - Multiplayer.it",
         "https://multiplayer.it/notizie/saldi-natale-ps-store-affari.html", 0, "", "Multiplayer.it"),
]}
d13, n13, a13 = giro("GIRO 13 — partono i Saldi di Natale del PS Store", g13, azzera=True)
print()
controlla("arriva UNA notifica, anche se ne parlano due siti", len(a13) == 1)
controlla("e' una notifica sul PlayStation Store", a13 and radar.contiene(a13[0][1], radar.P_STORE))
controlla("senza il doppione «PS Store: PlayStation Store ...»",
          a13 and not a13[0][1].startswith("PS Store: PlayStation Store"))
controlla("si ricorda di aver avvisato QUEL saldo (Natale)",
          "natale" in (d13["stato"].get("saldiAvvisati") or {}))

# ---------------------------------------------------------------- giro 14
g14 = {U["Google News (sconti PS Store)"]: [
    voce("Spider-Man 2 in sconto al minimo storico sul PS Store - Multiplayer.it",
         "https://multiplayer.it/notizie/spider-man-2-sconto-ps-store.html", 0, "", "Multiplayer.it"),
    voce("Saldi PS Store: gli ultimi giorni per approfittarne - SpazioGames",
         "https://www.spaziogames.it/saldi-ps-store-ultimi-giorni/", 0, "", "SpazioGames"),
]}
d14, n14, a14 = giro("GIRO 14 — uno sconto singolo, e un altro articolo sugli stessi saldi", g14,
                     ora=alle(11))
print()
spidey = per_url(n14, "spider-man-2-sconto")
controlla("lo sconto su Spider-Man 2 e' nel tema «sconti»", spidey and spidey["tema"] == "sconti")
controlla("e va nel riassunto della sera", spidey and spidey["avviso"] == "sera")
controlla("i saldi gia' annunciati NON riavvisano subito (pausa di 10 giorni)", len(a14) == 0)

# ---------------------------------------------------------------- giro 15
g15 = {
    U["Google News (esclusive PlayStation)"]: [
        voce("Ghost of Yotei 2 annunciato: esclusiva PS5 - Everyeye.it",
             "https://www.everyeye.it/notizie/ghost-of-yotei-2-annunciato.html", 0, "", "Everyeye.it")],
    U["Google News (uscite PS5)"]: [
        voce("I giochi in uscita a gennaio 2027 su PS5 - SpazioGames",
             "https://www.spaziogames.it/giochi-in-uscita-gennaio-2027-ps5/", 0, "", "SpazioGames")],
    U["Google News (caro chip, italiano)"]: [
        voce("Memorie NAND, nuovi rincari: le console tremano - HDblog",
             "https://www.hdblog.it/nand-rincari-console/", 0, "", "HDblog")],
}
d15, n15, a15 = giro("GIRO 15 — sera: parte il riassunto", g15, ora=alle(19, 10))
print()
controlla("arriva UNA notifica sola: il riassunto", len(a15) == 1)
controlla("il titolo e' «PlayStation oggi: ...»", a15 and a15[0][1].startswith("PlayStation oggi:"))
corpo = a15[0][2] if a15 else ""
controlla("dentro ci sono le uscite (esclusiva + riepilogo)", "Uscite e giochi (2)" in corpo)
controlla("dentro ci sono gli sconti singoli", "Sconti PS Store" in corpo and "Spider-Man 2" in corpo)
controlla("dentro c'e' il caro chip", "Caro chip (1)" in corpo)
controlla("NON ci sono i saldi gia' avvisati subito stamattina", "al via i Saldi di Natale" not in corpo)
controlla("la pagina scrive che il riassunto e' partito",
          str(d15["stato"].get("riassuntoEsito", "")).startswith("inviato"))

# ---------------------------------------------------------------- giro 16
g16 = {U["Google News (esclusive PlayStation)"]: [
    voce("Marathon: Bungie mostra la nuova mappa - VGC",
         "https://www.videogameschronicle.com/news/marathon-nuova-mappa/", 0, "", "VGC")]}
d16, n16, a16 = giro("GIRO 16 — stessa sera, piu' tardi: una notizia nuova", g16, ora=alle(21))
print()
controlla("nessun secondo riassunto nella stessa sera", len(a16) == 0)
mara = per_url(n16, "marathon")
controlla("la notizia nuova aspetta il riassunto di domani", mara and mara["avviso"] == "sera")

# ---------------------------------------------------------------- giro 17
d17, n17, a17 = giro("GIRO 17 — il giorno dopo, mattina: niente riassunto di mattina", {},
                     ora=alle(9, giorni=1))
print()
controlla("di mattina il riassunto non parte", len(a17) == 0)

# ---------------------------------------------------------------- giro 18
d18, n18, a18 = giro("GIRO 18 — il giorno dopo, sera: riassunto con quello che mancava", {},
                     ora=alle(18, 45, giorni=1))
print()
controlla("parte il riassunto", len(a18) == 1)
controlla("contiene la notizia di ieri sera tardi (Marathon)", a18 and "Marathon" in a18[0][2])
controlla("e NON ripete quelle gia' riassunte ieri", a18 and "Ghost of Yotei" not in a18[0][2])
controlla("conta giusto: 1 novità", a18 and a18[0][1] == "PlayStation oggi: 1 novità")

# ---------------------------------------------------------------- giro 19
d19, n19, a19 = giro("GIRO 19 — due giorni dopo, sera, nessuna novita'", {},
                     ora=alle(19, 30, giorni=2))
print()
controlla("nelle sere senza novita' nessun messaggio", len(a19) == 0)
controlla("la pagina lo dice", "nessuna novità" in str(d19["stato"].get("riassuntoEsito", "")))

# ============================================================================
#  TERZA PARTE: i difetti trovati l'11 dicembre sul primo controllo vero.
#  Dove possibile, con i titoli VERI di quel giorno.
# ============================================================================

# ---------------------------------------------------------------- giro 20
# IL PIU' GRAVE: la notizia dei preordini aperti scartata come doppione di una
# speculazione uscita giorni prima (somiglianza 0,62, soglia 0,55).
g20a = {U["Google News (preordini, inglese)"]: [
    voce("PS6 preorders: when will they go live at PlayStation Direct? - VGC",
         "https://www.videogameschronicle.com/news/ps6-preorders-when/", 2, "", "VGC")]}
d20a, _, a20a = giro("GIRO 20a — giorni prima: un articolo che SPECULA sui preordini", g20a, azzera=True)
print()
controlla("una DOMANDA sui preordini NON accende il rosso", d20a["stato"]["preordine"] == "non-ancora")
controlla("e non grida «PREORDINA ADESSO»", not any("PREORDINA" in t for _, t, _ in a20a))
controlla("al massimo una notifica PS6 normale, non urgente",
          all(p != "urgent" for p, _, _ in a20a))
g20x = {U["Google News (preordini, italiano)"]: [
    voce("PS6, quando aprono i preordini? Ecco cosa sappiamo - SpazioGames",
         "https://www.spaziogames.it/ps6-quando-preordini/", 1, "", "SpazioGames"),
    voce("PS6: i preordini dovrebbero aprire a marzo secondo un insider - Everyeye.it",
         "https://www.everyeye.it/notizie/ps6-preordini-marzo-insider.html", 1, "", "Everyeye.it")]}
d20x, _, _ = giro("GIRO 20x — altre speculazioni: una domanda e un insider", g20x, ora=alle(11))
print()
controlla("domande e voci di insider non accendono nemmeno il GIALLO",
          d20x["stato"]["preordine"] == "non-ancora")
g20b = {U["Google News (preordini, inglese)"]: [
    voce("PS6 preorders are live now at PlayStation Direct - IGN",
         "https://www.ign.com/articles/ps6-preorders-live-now", 0, "", "IGN")]}
d20, n20, a20 = giro("GIRO 20b — il giorno X: i preordini sono APERTI", g20b, ora=alle(10, giorni=2))
print()
controlla("la notizia dei preordini aperti NON viene scartata come doppione",
          per_url(n20, "ps6-preorders-live-now") is not None)
controlla("e il semaforo diventa ROSSO", d20["stato"]["preordine"] == "adesso")
controlla("con la notifica PREORDINA ADESSO", a20 and "PREORDINA ADESSO" in a20[0][1])

# ---------------------------------------------------------------- giro 21
g21 = {U["Google News (PS Plus, giochi del mese)"]: [
    voce("PlayStation Plus: previsioni e speculazioni sui giochi gratis di gennaio 2027 - Everyeye.it",
         "https://www.everyeye.it/notizie/ps-plus-previsioni-gennaio-2027.html", 0, "", "Everyeye.it"),
    voce("PS Plus, quando saranno annunciati i giochi gratis di gennaio 2027? - SpazioGames",
         "https://www.spaziogames.it/ps-plus-quando-annunciati-gennaio-2027/", 0, "", "SpazioGames"),
    voce("PlayStation Plus: quando annunciano i nuovi giochi gratis di gennaio 2027? - Everyeye.it",
         "https://www.everyeye.it/notizie/ps-plus-quando-annunciano-gennaio.html", 0, "", "Everyeye.it"),
]}
d21, n21, a21 = giro("GIRO 21 — i TRE titoli veri dell'11 dicembre: speculazioni, non annunci", g21,
                     azzera=True)
print()
controlla("nessuna notifica per le speculazioni sui giochi del mese", len(a21) == 0)
controlla("e nessuna pausa avviata: l'annuncio vero potra' suonare",
          not d21["stato"].get("ultimoAvvisoPlus"))
controlla("le speculazioni restano in pagina, nel riassunto della sera",
          n21 and all(n["avviso"] == "sera" for n in n21))

g21b = {U["PlayStation Blog Italia"]: [
    voce("I giochi mensili di PlayStation Plus per gennaio: Ghost of Tsushima, Stray e altri",
         "https://blog.it.playstation.com/2026/12/30/giochi-mensili-ps-plus-gennaio/", 0, "")]}
d21b, n21b, a21b = giro("GIRO 21b — l'annuncio VERO sul blog di Sony", g21b, ora=alle(17, giorni=2))
print()
controlla("l'annuncio ufficiale dei giochi del mese suona subito", len(a21b) == 1
          and a21b[0][0] == "high")

# ---------------------------------------------------------------- giro 22
g22 = {U["Google News (sconti PS Store)"]: [
    voce("PlayStation Store scatenato per i The Game Awards: sconti fino al 90% su PS4 e PS5 - Everyeye.it",
         "https://www.everyeye.it/notizie/ps-store-the-game-awards-sconti.html", 0, "", "Everyeye.it"),
    voce("Il PlayStation Store dà il via agli sconti dei The Game Awards - Multiplayer.it",
         "https://multiplayer.it/notizie/ps-store-via-sconti-game-awards.html", 0, "", "Multiplayer.it"),
]}
d22, n22, a22 = giro("GIRO 22 — i saldi dei The Game Awards (titoli veri)", g22, azzera=True)
print()
controlla("i saldi dei The Game Awards sono riconosciuti come grande saldo", len(a22) == 1)
g22b = {U["Google News (sconti PS Store)"]: [
    voce("PS Store, al via i Saldi di fine anno: centinaia di giochi scontati - Everyeye.it",
         "https://www.everyeye.it/notizie/ps-store-saldi-fine-anno.html", 0, "", "Everyeye.it")]}
d22b, _, a22b = giro("GIRO 22b — una settimana dopo: i saldi di FINE ANNO", g22b, ora=alle(10, giorni=7))
print()
controlla("un saldo DIVERSO dentro i 10 giorni suona lo stesso", len(a22b) == 1)
g22c = {U["Google News (sconti PS Store)"]: [
    voce("Saldi PS Store: gli ultimi giorni per approfittarne - SpazioGames",
         "https://www.spaziogames.it/saldi-ps-store-ultimi-giorni-bis/", 0, "", "SpazioGames")]}
d22c, _, a22c = giro("GIRO 22c — un articolo sui saldi senza nome", g22c, ora=alle(11, giorni=8))
print()
controlla("un articolo sui saldi senza nome NON suona se un saldo e' appena stato avvisato",
          len(a22c) == 0)
g22d = {U["Google News (sconti PS Store)"]: [
    voce("PS Store: quando iniziano i saldi di primavera? - Everyeye.it",
         "https://www.everyeye.it/notizie/quando-saldi-primavera.html", 0, "", "Everyeye.it")]}
_, _, a22d = giro("GIRO 22d — una DOMANDA sui saldi", g22d, ora=alle(11, giorni=30))
print()
controlla("una domanda sui saldi non suona", len(a22d) == 0)

# ---------------------------------------------------------------- giro 23
g23 = {
    U["Google News (esclusive PlayStation)"]: [
        voce("Jak and Daxter compie 25 anni: Naughty Dog festeggia con un tema PS5 - Everyeye.it",
             "https://www.everyeye.it/notizie/jak-daxter-25-anni.html", 0, "", "Everyeye.it"),
        voce("PlayStation e San Carlo: Snack and Play porta PS5 e Astro Bot nei supermercati - CorriereNerd.it",
             "https://www.corrierenerd.it/san-carlo-snack-play/", 0, "", "Multiplayer.it"),
        voce("Invincible VS Collector's Edition per PS5 è su Amazon al minimo storico - Multiplayer.it",
             "https://multiplayer.it/notizie/invincible-collector-amazon.html", 0, "", "Multiplayer.it"),
        voce("God of War Laufey rimandato al 20 maggio 2027 - Everyeye.it",
             "https://www.everyeye.it/notizie/god-of-war-laufey-rimandato.html", 0, "", "Everyeye.it"),
        voce("God of War Laufey torna con il trailer della storia - Multiplayer.it",
             "https://multiplayer.it/notizie/god-of-war-laufey-trailer-storia.html", 0, "", "Multiplayer.it"),
        voce("Il nuovo trailer della storia di God of War Laufey presenta la magia di Faye - SpazioGames",
             "https://www.spaziogames.it/god-of-war-laufey-nuovo-trailer-storia/", 0, "", "SpazioGames"),
    ],
    U["Google News (caro chip, italiano)"]: [
        voce("GTA 6 su PS5 crasha e scatta? Ecco come risolvere i problemi di framerate - Everyeye.it",
             "https://www.everyeye.it/notizie/gta-6-framerate.html", 0, "", "Everyeye.it"),
        voce("Prezzi della RAM alle stelle: console più care nel 2027 - HDblog",
             "https://www.hdblog.it/ram-prezzi-console-2027/", 0, "", "HDblog"),
    ],
}
d23, n23, a23 = giro("GIRO 23 — le uscite vere dell'11 dicembre, col rumore dentro", g23, azzera=True)
print()
controlla("l'anniversario di Jak and Daxter resta fuori", per_url(n23, "jak-daxter") is None)
controlla("la promo delle patatine resta fuori", per_url(n23, "san-carlo") is None)
controlla("l'offerta su Amazon resta fuori (non e' il PS Store)", per_url(n23, "invincible") is None)
rinvio = per_url(n23, "rimandato")
controlla("il rinvio di God of War e' «importante»", rinvio and rinvio["importanza"] == "alta")
trailer = [n for n in n23 if "trailer" in n["url"]]
controlla("lo stesso trailer raccontato da due siti entra una volta sola", len(trailer) == 1)
controlla("e un trailer NON e' «importante»", trailer and trailer[0]["importanza"] == "media")
controlla("«framerate» NON e' caro chip: «ram» va cercata come parola intera",
          per_url(n23, "gta-6-framerate") is None or per_url(n23, "gta-6-framerate")["tema"] != "chip")
ram = per_url(n23, "ram-prezzi")
controlla("«prezzi della RAM» invece si'", ram and ram["tema"] == "chip")

# ---------------------------------------------------------------- giro 24
g24 = {U["PlayStation Blog"]: [
    voce("Gran Turismo 7 Spec IV (Part 2) launches today", "https://blog.playstation.com/2026/12/11/gt7-spec-iv/",
         0, "The Player's update is here."),
    voce("PlayStation 6: our first look at the next generation", "https://blog.playstation.com/2027/02/01/ps6-first-look/",
         0, "Today we share the first details of PlayStation 6."),
]}
_, n24, _ = giro("GIRO 24 — il blog inglese: un gioco e una notizia PS6", g24, azzera=True)
print()
controlla("dal blog inglese il gioco resta fuori (c'e' gia' il blog italiano)",
          per_url(n24, "gt7-spec-iv") is None)
controlla("ma la notizia PS6 entra", per_url(n24, "ps6-first-look") is not None)

# ---------------------------------------------------------------- resoconto
print("\n" + "=" * 78)
falliti = [d for d, ok in ESITI if not ok]
print(f"COLLAUDO: {len(ESITI) - len(falliti)} su {len(ESITI)} verifiche superate")
for d in falliti:
    print("  FALLITA:", d)
for f in (radar.FILE_DATI, radar.FILE_VISTI):
    if os.path.exists(f):
        os.remove(f)
print("file di prova cancellati. docs/dati.json non e' mai stato toccato.")
sys.exit(1 if falliti else 0)
