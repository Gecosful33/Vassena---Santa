# Vassena-Santa: guida semplice

## Cos'è

È una pagina web che mostra, per le nostre due case in affitto (Santa e Vassena), quando ci sono ospiti, quando le case sono libere e quanto guadagnano.
La pagina è protetta da una password: senza password non si vede niente.

## Come funziona

- Ogni notte un programma entra nei siti dei gestori delle case, come farebbe una persona, e copia le date delle prenotazioni e i guadagni.
  Su quei siti **guarda e basta**: non cambia nulla.
- Poi controlla che i numeri tornino. Se qualcosa non torna, non pubblica niente di nuovo e la pagina tiene i dati del giorno prima.
- Infine aggiorna la pagina e la chiude a chiave con la password di famiglia.
- Ogni ora la pagina mostra anche se il WiFi delle case funziona, se il riscaldamento è acceso e quanto è alto il lago a Vassena.

## Come si usa

1. Apri il link della pagina e scrivi la password.
2. In alto scegli la casa.
3. Guardi il calendario, chi arriva nei prossimi giorni e i conti.
4. Se la famiglia vuole usare una casa, premi **«Aggiungi un periodo»**: scegli date e famiglia e salvi. Lo vedono subito tutti.
5. Se la pagina dice **«Da far bloccare al gestore»**, premi **«Chiedi il blocco su WhatsApp»** e manda il messaggio già pronto al gestore.
6. **«Aggiorna ora»** fa ricontrollare subito i siti dei gestori, senza aspettare la notte.

## Cosa vogliono dire i dati

**Colori del calendario**
- **Ospiti**: la casa è prenotata.
- **Bloccata**: la casa non si può prenotare (la usiamo noi o è chiusa).
- **Libera**: oggi nessuno l'ha prenotata, ma un ospite può farlo in qualsiasi momento.

**I tuoi periodi**
- **Bloccata sul portale**: tutto a posto, nessun ospite può prendere quelle date.
- **Da far bloccare al gestore**: attenzione, un ospite può ancora prenotarle.
- **Ci sono ospiti**: qualcuno ha prenotato prima di noi, bisogna cambiare date.

**I conti**
- **Notti vendute**: quante notti la casa è stata affittata.
- **Prezzo medio a notte**: quanto paga in media un ospite per una notte.
- **Incasso lordo**: tutto quello che pagano gli ospiti.
- **Incasso netto**: quello che resta a noi dopo gestore, siti di prenotazione e tasse.
- **Spese**: i costi della casa in un anno (bollette, manutenzione, ecc.).
- **Margine**: incasso netto meno spese, cioè quanto si guadagna davvero.
- **Notti di pareggio**: quante notti bisogna affittare per pagare tutte le spese.

Attenzione: durante l'anno gli incassi crescono man mano che arrivano prenotazioni, mentre le spese sono già quelle di tutto l'anno. Per questo a inizio anno il margine sembra più basso di quello che sarà.

## Cosa si può fare

- Vedere prenotazioni, date libere e guadagni di ogni casa.
- Segnare, cambiare o cancellare i periodi in cui la famiglia usa una casa.
- Chiedere al gestore di bloccare le date con un messaggio WhatsApp già scritto.
- Ricevere una mail quando ci sono date da bloccare o quando il lago è troppo alto.

## Cosa non si può fare

- **Prenotare o bloccare date** sui siti dei gestori: lo fa solo il gestore.
- **Accendere o spegnere** il riscaldamento: la pagina lo mostra e basta.
- **Vedere chi sono gli ospiti**: nomi e dati personali non vengono mai presi.
- **Dare accessi diversi**: chi ha la password vede tutto, conti compresi. Per togliere l'accesso a qualcuno bisogna cambiare la password.
- **Fidarsi di «Libera»**: vuol dire libera adesso, non riservata a noi.

## Come si installa

Si fa una volta sola, da GitHub (il sito dove sta il programma):

1. Inserire nelle impostazioni del progetto le password dei siti dei gestori e la password di famiglia.
2. Attivare la pubblicazione della pagina (GitHub Pages).
3. Avviare il primo aggiornamento a mano. Alla fine GitHub mostra il link della pagina.
4. Mandare link e password alla famiglia.

Opzioni in più: permettere alla famiglia di segnare i periodi, aggiungere le spese con un file Excel, mettere le foto delle case e collegare le app del riscaldamento.
I passaggi dettagliati sono nel file README.

**Se qualcosa non va**: la pagina avvisa da sola quando i dati sono vecchi, e GitHub manda una mail al proprietario se l'aggiornamento notturno non riesce.
