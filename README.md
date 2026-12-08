# Radar PS6 — la versione che funziona da sola

Controlla le novità su PS6, sul caro chip e sui preordini **ogni mezz'ora**, aggiorna
una pagina web tua e ti manda una **notifica sul telefono** quando c'è qualcosa che conta.

Gira sui server di GitHub. **Non costa niente, non usa nessuna intelligenza artificiale
e non dipende da nessun abbonamento.** Continua a funzionare anche se non apri Claude per sei mesi.

---

## Cosa devi fare: 8 passi, una ventina di minuti

### 1. Installa l'app delle notifiche

Sul telefono installa **ntfy** (si chiama proprio così, è gratis e senza registrazione):
Play Store o App Store.

### 2. Scegli il tuo nome segreto

Apri ntfy, tocca **+** e iscriviti a un argomento. Il nome lo inventi tu, ma
**trattalo come una password**: chi lo indovina può mandarti notifiche.

Non `ps6`. Qualcosa come: `ps6-sebastiano-k7m2x9`

Scrivitelo: ti serve al passo 5.

### 3. Crea il repository su GitHub

Vai su **github.com → New repository**:

- Nome: `radar-ps6`
- **Public** ← importante: sui repository pubblici GitHub non ti conta i minuti.
  Qui dentro non c'è niente di privato, solo link di notizie.
- Non aggiungere README, .gitignore o licenza.
- **Create repository**

### 4. Carica i file

Nella pagina del repository appena creato: **uploading an existing file** →
trascina dentro **tutto il contenuto** della cartella `radar-ps6` (comprese le
cartelle `.github` e `docs`) → **Commit changes**.

> Se la cartella `.github` non si trascina perché il nome comincia con un punto,
> carica prima gli altri file, poi usa **Add file → Create new file** e scrivi
> come nome `.github/workflows/radar.yml`, incollandoci dentro il contenuto di quel file.

### 5. Metti dentro il nome segreto

**Settings → Secrets and variables → Actions → New repository secret**

- Name: `NTFY_TOPIC`
- Secret: il nome che hai scelto al passo 2
- **Add secret**

### 6. Dai il permesso di scrivere

**Settings → Actions → General → Workflow permissions** →
scegli **Read and write permissions** → **Save**.

Senza questo il radar trova le notizie ma non riesce a salvarle nella pagina.

### 7. Accendi la pagina

**Settings → Pages**

- Source: **Deploy from a branch**
- Branch: **main**, cartella: **/docs**
- **Save**

Dopo un paio di minuti la tua pagina è qui:
`https://TUONOME.github.io/radar-ps6/`

### 7-bis. Installa l'app sul telefono

Apri quell'indirizzo **col telefono** e aggiungila alla schermata iniziale:

- **Android (Chrome):** menu **⋮** → *Installa app* (o *Aggiungi a schermata Home*)
- **iPhone (Safari):** tasto **Condividi** → *Aggiungi a Home*

Da quel momento hai l'icona nera con la spia arancione tra le tue app. Si apre a
tutto schermo, senza barre del browser, e **funziona anche senza rete**: mostra
l'ultimo controllo salvato. Quando torni online si aggiorna da sola.

### 8. Prova subito

**Actions** → se compare un avviso verde, clicca *I understand my workflows, go ahead and enable them* →
**Radar PS6** → **Run workflow** → **Run workflow**.

Dopo un minuto: guarda la pagina (dovrebbe dire «Ultimo controllo» con l'ora di adesso)
e guarda se arriva la notifica. Da qui in poi va da solo.

---

## Da sapere

**Quanto spesso controlla.** Ogni mezz'ora, ai minuti 7 e 37. Sono minuti strani di
proposito: allo scoccare dell'ora i server di GitHub sono intasati e i controlli partono tardi.

**Quando si avvicinano i preordini**, portalo a ogni 10 minuti: apri
`.github/workflows/radar.yml`, cambia la riga del cron in `- cron: '*/10 * * * *'`
e poco sotto `OGNI_MINUTI: '10'`.

**Il semaforo sale da solo, ma non scende mai da solo.** Se diventa rosso per sbaglio,
si rimette a posto a mano: apri `docs/dati.json`, cerca `"preordine"` e rimetti
`"non-ancora"`. Scendere è una decisione tua, non di un programma.

**Se non apri il repository per 60 giorni**, GitHub mette in pausa i controlli automatici.
Ti avvisa per email prima di farlo, e si riattiva con un clic. Oppure passa ogni tanto
a spuntare qualcosa nel piano.

**Lo «Stato delle fonti»**, in fondo alla pagina, dice quali fonti hanno risposto
all'ultimo controllo. Se una resta «da controllare» per giorni, il suo indirizzo è
cambiato: si corregge in `radar.py`, in alto, nelle liste `FONTI` e `SENTINELLE`.

**Il controllo dei negozi è il pezzo più fragile.** Amazon e gli altri a volte bloccano
i programmi automatici, e nella pagina lo vedrai scritto. Per questo il passo «Avvisi dei
negozi attivati» è nel piano: le email di «Avvisami» di PlayStation Direct, Amazon e
MediaWorld arrivano dai negozi stessi e non dipendono da niente di tutto questo.
Tienile come seconda rete.

**Le spunte del piano** restano salvate nel browser del telefono. Se cambi telefono o
cancelli i dati del sito, ricominciano da zero.

---

## Cosa c'è dentro

| File | A cosa serve |
|---|---|
| `radar.py` | Il radar. Fonti, parole che decidono l'importanza, semaforo, notifica. È tutto qui, commentato in italiano. |
| `.github/workflows/radar.yml` | L'orologio: dice a GitHub quando far partire il radar. |
| `docs/index.html` | La pagina che guardi. |
| `docs/dati.json` | I dati che la pagina mostra. Lo riscrive il radar a ogni controllo. |
| `visti.json` | L'elenco di quello che ha già visto, per non riproporti due volte la stessa notizia. |

### Come decide (nessuna IA, solo regole)

- **Scarta i doppioni**: stesso indirizzo, oppure stesso titolo ripreso da un altro sito
  (confronto sulle parole del titolo).
- **Ufficiale** = arriva da un sito Sony, o lo dice un giornale serio con parole da annuncio.
  **Analisi** = TrendForce e simili. Tutto il resto è **indiscrezione**.
- **Importanza alta** = Sony che parla della nuova console, qualunque cosa sui preordini,
  un rinvio o un aumento di prezzo da fonte seria.
- La notifica parte **solo** per importanza alta o media, o se cambia il semaforo.
  Nelle giornate mute non ti disturba.
- Sa che Sony, quando annuncerà la console, **non** scriverà «PS6»: riconosce anche
  «the future of PlayStation», «the next PlayStation console», «la prossima generazione».

Pagina personale e non ufficiale, non collegata a Sony.
