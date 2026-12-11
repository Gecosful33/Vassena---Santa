# Vassena-Santa: guida rapida

**Cos'è.** È un calendario privato per le due case in affitto breve (Santa e Vassena). Le mostra in un'unica pagina web cifrata.
Ogni notte un job automatico (GitHub Actions, 02:17 UTC) entra nei portali Krossbooking dei gestori in **sola lettura**.
Scarica disponibilità e statistiche dell'anno in corso e del successivo, ne verifica la coerenza, cifra il risultato e lo pubblica su GitHub Pages.
Non c'è un server applicativo né un database: la pagina è un file statico. Si decifra solo nel browser di chi conosce la password.

## 1. Come funziona

| Componente | Ruolo |
|---|---|
| **Job notturno** (`casecal sync`) | login al portale → griglia annuale, statistiche, elenco prenotazioni → logout → controlli → cifratura → pubblicazione |
| **Pagina web** | unico file HTML. Decifra in locale (WebCrypto) e mostra calendario, conti e pannello |
| **Registro di famiglia** | i periodi d'uso inseriti dalla famiglia, salvati come commenti cifrati di una issue GitHub |
| **Bucket Cloudflare R2** (privato) | foglio Excel delle spese (per il P&L) e foto delle case, letti dal job con una chiave read-only |
| **Pannello di controllo** (ogni ora) | stato del WiFi, del clima (Vaillant, Daikin, Airzone) e livello del Lago di Como (laghi.net) |

La cifratura usa PBKDF2-SHA256 con 600.000 iterazioni e AES-256-GCM. Senza password non si legge nulla, nemmeno i nomi delle case.

## 2. Come si usa

1. Aprire l'indirizzo della pagina (`https://<utente>.github.io/<repository>/`) e inserire la password di famiglia.
   «Ricorda su questo dispositivo» salva la chiave derivata, non la password. «Blocca» la cancella.
2. Scegliere la casa dalle schede in alto. Il dispositivo ricorda l'ultima scelta.
3. Consultare le sezioni: pannello di controllo, prossimi ospiti, calendario, «Chi usa la casa» e area proprietà.
4. Per segnare un soggiorno della famiglia: **«Aggiungi un periodo»**, oppure toccare un giorno del calendario.
   Si indicano casa, check-in, check-out, famiglia, nota e autore. Ogni periodo si può modificare o eliminare.
5. Se un periodo risulta «Da far bloccare al gestore», usare **«Chiedi il blocco su WhatsApp»**. Apre WhatsApp con il messaggio già pronto, da inviare a mano al gestore.
6. **«Aggiorna ora»** rilegge subito i portali. La pagina si ricarica da sola entro qualche minuto (al massimo 20).
7. **«P&L»** (se attivo) mette a confronto i ricavi e le spese di tutte le case per l'anno scelto.

## 3. Cosa vogliono dire i dati

**Stati del calendario.** Le barre vanno dalle 15:00 del giorno di arrivo alle 11:00 di quello di partenza.
- **Ospiti** (barra piena): c'è una prenotazione.
- **Bloccata** (barra chiara): date chiuse alla vendita dal proprietario o dal gestore.
- **Libera**: nessuna prenotazione e nessun blocco *all'ultimo aggiornamento*. Le date restano in vendita e un ospite può prenotarle in qualsiasi momento.

**Stato di un periodo di famiglia rispetto al portale.**
- **Bloccata sul portale**: tutte le notti sono chiuse alla vendita. Il periodo è sicuro.
- **Da far bloccare al gestore**: alcune notti sono ancora prenotabili.
- **Ci sono ospiti in quelle date**: nel frattempo è arrivata una prenotazione e il periodo va spostato.
- **Non verificabile**: il portale non pubblica ancora quelle date, oppure non è stato letto quella notte.

**KPI dell'area proprietà e del P&L.** Gli importi vengono dai portali. Quelli calcolati sono indicati con *.
| Voce | Significato |
|---|---|
| Notti vendute / Occ. | room nights vendute e tasso di occupazione del mese |
| ADR | prezzo medio giornaliero per notte venduta, ponderato sulle notti |
| Ricavo lordo* | notti × ADR |
| Trattenute | lordo − netto: quanto va a gestore, OTA e fisco, con la sua incidenza % |
| Ricavo netto | netto proprietario dichiarato dal portale |
| Margine / Margine % | ricavo netto − spese annue; il margine in percentuale sul netto |
| Notti di pareggio | spese ÷ netto medio per notte (arrotondato per eccesso): le notti che servono a coprire le spese |

Per l'anno in corso le entrate sono il **booked-to-date**, cioè le prenotazioni acquisite finora, e crescono durante l'anno. Le spese invece sono già quelle dell'anno intero.
Per questo a inizio anno il margine è sottostimato.
A Vassena il gestore registra i soggiorni del proprietario come prenotazioni a importo zero. Nelle statistiche quelle notti contano come vendute: abbassano l'ADR e alzano le notti di pareggio.

## 4. Cosa si può fare

- Vedere disponibilità, prossimi arrivi (date, canale, numero di ospiti) e i conti mensili e annuali di ogni casa.
- Inserire, modificare ed eliminare i periodi d'uso della famiglia. Più famiglie possono condividere le stesse notti.
- Ricevere una mail da GitHub quando ci sono date da far bloccare, con un promemoria ogni lunedì, e quando il lago supera la soglia (100 cm attenzione, 120 cm allarme).
- Confrontare ricavi netti e costi per casa con il P&L, voce per voce.
- Forzare un aggiornamento con «Aggiorna ora».

## 5. Cosa non si può fare

- **Scrivere sui portali**: segnare un periodo non blocca nessuna data. Il blocco va chiesto al gestore.
- **Comandare gli impianti**: il pannello legge soltanto, non accende né spegne il clima.
- **Vedere i dati dei singoli ospiti**: nomi, nazionalità e importi delle singole prenotazioni non vengono mai letti né pubblicati. I conti sono aggregati per mese e per anno.
- **Gestire permessi diversi**: c'è un solo livello di accesso, e chi ha la password vede tutto, conti compresi.
  Per revocare un accesso bisogna cambiare la password (`FAMILY_PASSPHRASE`) e il token del registro.
- **Fidarsi di una data «Libera» come prenotabile per sé**: il dato vale all'ultimo aggiornamento, quindi le date vanno fatte bloccare.
- **Inserire periodi che si sovrappongono a ospiti** o più lunghi di 366 notti: la pagina li rifiuta.

## 6. Come si installa

Prerequisiti: un account GitHub con 2FA, il repository (pubblico) e le credenziali dei portali Krossbooking. Facoltativi: Cloudflare R2 e gli account delle app del clima.

1. **Secret** (`Settings → Secrets and variables → Actions`):
   - `SANTA_KB_URL`, `SANTA_KB_USER`, `SANTA_KB_PASS`
   - gli stessi tre per `VASSENA_`
   - `FAMILY_PASSPHRASE`: almeno 16 caratteri. Si genera con `python -m casecal passphrase`.
2. **GitHub Pages**: `Settings → Pages → Source: GitHub Actions`.
3. Portare il codice sul ramo **`main`**: i workflow pianificati partono solo da lì.
4. **Primo avvio**: `Actions → Aggiornamento notturno → Run workflow`. L'indirizzo della pagina compare nel riepilogo del job.
5. **Facoltativi**:
   - `FAMILY_LOG_TOKEN`: token fine-grained con il solo permesso *Issues: Read and write* su questo repository. Abilita «Chi usa la casa».
   - `FAMILY_GROUPS`: l'elenco delle famiglie proposte nel modulo.
   - `COSTS_R2_URL`, `COSTS_R2_ACCESS_KEY_ID`, `COSTS_R2_SECRET_ACCESS_KEY`: abilitano il P&L e le foto. Nel bucket vanno il foglio `.xlsx` con un foglio per anno e le foto `santa.jpg` e `vassena.jpg`.
   - Secret delle app clima per il pannello: `AIRZONE_*`, `VAILLANT_*`, `DAIKIN_*`.
6. **Condividere** l'indirizzo e la password con la famiglia.

Per lo sviluppo in locale:
```bash
pip install -r requirements-dev.txt
python -m pytest
python -m casecal demo --out dist-demo   # pagina di prova con dati inventati
python -m casecal check                  # verifica configurazione e secret, senza rete
```

**Se qualcosa non va.** La pagina avvisa da sola quando i dati sono vecchi, per esempio «Dati non aggiornati» se l'aggiornamento ha più di 36 ore.
Quando il job fallisce, GitHub manda una mail. La causa si legge nel log di Actions, e il README ne elenca le soluzioni.
Se un portale non risponde, la casa resta con gli ultimi dati validi: un calendario non verificato non viene mai pubblicato.
