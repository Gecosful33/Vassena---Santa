# Vassena-Santa: guida semplice

> Le immagini vengono dalla versione di prova della pagina: case, date e importi sono inventati. La pagina vera è identica, ma con le nostre case.

## Cos'è

È una pagina che mostra, per le nostre due case in affitto (Santa e Vassena), quando ci sono ospiti, quando le case sono libere e quanto guadagnano.
È protetta da una password: senza password non si vede niente.

## Come funziona

- Ogni notte la pagina va a leggere i siti dei gestori delle case e copia le date delle prenotazioni e i guadagni.
  Su quei siti **guarda e basta**: non cambia nulla.
- Se qualcosa non torna, la pagina tiene i dati del giorno prima.
- Ogni ora controlla anche WiFi, riscaldamento e altezza del lago a Vassena.

## Come si installa sul telefono

1. Apri il link della pagina (quello che ti abbiamo mandato) con il browser del telefono: Safari su iPhone, Chrome su Android.
2. Premi **Condividi** (il quadrato con la freccia verso l'alto) e scegli **«Aggiungi alla schermata Home»**.
   Su Android: menu con i tre puntini → «Aggiungi a schermata Home».
   Sul telefono compare questa icona:

   <img src="docs/guida/00-icona.jpg" width="90" alt="Icona dell'app sul telefono">

3. Apri l'icona, scrivi la password e premi **«Apri il calendario»**.
   Lascia la spunta su «Ricorda su questo dispositivo»: così la password non la chiede più.

<img src="docs/guida/01-password.png" width="260" alt="Schermata della password">

## Come si usa

**1. Scegli la casa.** In alto ci sono le case. Toccane una per vederla. «P&L» mostra i conti di tutte e due insieme.

<img src="docs/guida/02-schermata-iniziale.png" width="260" alt="Schermata iniziale con le case">

**2. Pannello di controllo.** Dice se il WiFi funziona, se il riscaldamento è acceso e la temperatura in casa.
A Vassena mostra anche quanto è alto il lago. Se il lago sale troppo compare un avviso giallo: bisogna controllare la barca.
«Non rilevato» vuol dire che quel dato oggi non è arrivato: non è un guasto della casa.

<img src="docs/guida/03-pannello.png" width="260" alt="Pannello di controllo">

**3. Prossimi ospiti.** Chi arriva, quando parte, quante notti resta, quante persone sono e da dove ha prenotato (Airbnb, Booking…).
Gli ospiti entrano dalle 15:00 ed escono entro le 11:00.

<img src="docs/guida/04-prossimi-ospiti.png" width="260" alt="Prossimi ospiti">

**4. Calendario.** Ogni barra colorata è un soggiorno.
- **Barra piena**: ci sono ospiti.
- **Barra chiara («Bloccata»)**: la casa non si può prenotare.
- **Barra con il nome della famiglia**: la usiamo noi.
- **Nessuna barra**: la casa è libera, ma solo *per ora*. Un ospite può prenotarla in qualsiasi momento.

Tocca un giorno per vedere i dettagli o per segnare che la casa la usi tu.

<img src="docs/guida/05-calendario.png" width="260" alt="Calendario">

**5. Chi usa la casa.** Qui ci sono i periodi in cui la famiglia usa le case. Ognuno ha un'indicazione:
- ✅ **Bloccata sul portale**: tutto a posto, nessun ospite può prendere quelle date.
- ⚠️ **Da far bloccare al gestore**: attenzione, un ospite può ancora prenotarle.
- ❌ **Ci sono ospiti in quelle date**: qualcuno ha prenotato prima, bisogna cambiare date.

<img src="docs/guida/06-chi-usa-la-casa.png" width="260" alt="Chi usa la casa">

**6. Aggiungere un periodo.** Premi **«Aggiungi un periodo»** e scegli casa, giorno di arrivo e di partenza e famiglia.
Puoi aggiungere una nota. Scrivi il tuo nome e salva: lo vedono subito tutti.
Se compare «Date non ancora bloccate», premi **«Chiedi il blocco su WhatsApp»**: si apre WhatsApp con il messaggio per il gestore già scritto, e tu devi solo inviarlo.

<img src="docs/guida/07-aggiungi-periodo.png" width="260" alt="Modulo per aggiungere un periodo">

**7. Conti della casa («Area proprietà»).** In alto scegli l'anno.
- **Netto proprietario**: quello che resta a noi dopo gestore, siti di prenotazione e tasse.
- **Ricavo lordo**: tutto quello che hanno pagato gli ospiti.
- **Netto su lordo**: quanto resta a noi su ogni 100 € pagati dagli ospiti.
- **Notti vendute**: quante notti la casa è stata affittata.
- **Occupancy**: quanta parte dell'anno la casa è stata affittata.
- **ADR medio**: quanto paga in media un ospite per una notte.

Il grafico mostra quanto abbiamo guadagnato ogni mese.

<img src="docs/guida/08-conti.png" width="260" alt="Conti della casa">

**8. P&L (conto economico).** Mette insieme guadagni e spese di tutte e due le case.
- **Ricavi netti**: quanto abbiamo incassato.
- **Spese annue**: tasse sulla casa, bollette, manutenzione, assicurazione…
- **Margine**: ricavi meno spese, cioè quanto si guadagna davvero.
- **Notti di pareggio**: quante notti bisogna affittare per pagare tutte le spese.

Durante l'anno i ricavi crescono man mano che arrivano prenotazioni, mentre le spese sono già quelle di tutto l'anno.
Per questo a inizio anno il margine sembra più basso di quello che sarà.

<img src="docs/guida/09-pl.png" width="260" alt="P&L">

**9. «Aggiorna ora».** Fa ricontrollare subito i siti dei gestori, senza aspettare la notte. Dopo qualche minuto la pagina si aggiorna da sola.

## Cosa si può fare

- Vedere prenotazioni, date libere e guadagni di ogni casa.
- Segnare, cambiare o cancellare i periodi in cui la famiglia usa una casa.
- Chiedere al gestore di bloccare le date con un messaggio WhatsApp già pronto.
- Controllare WiFi, riscaldamento e lago da lontano.

## Cosa non si può fare

- **Prenotare o bloccare date** sui siti dei gestori: lo fa solo il gestore.
- **Accendere o spegnere** il riscaldamento: la pagina lo mostra e basta.
- **Vedere chi sono gli ospiti**: nomi e dati personali non vengono mai presi.
- **Fidarsi di una casa libera**: «libera» vuol dire libera adesso, non tenuta per noi. Prima di organizzarsi bisogna far bloccare le date.

## Se qualcosa non va

- Se compare **«Dati non aggiornati»**, la pagina non è riuscita a leggere i siti dei gestori: mostra gli ultimi dati buoni. Di solito si sistema da sola la notte dopo.
- Se la password non funziona più, chiedi quella nuova.
- Su un telefono o computer che usano anche altri, premi **«Blocca»** (in alto a destra) quando hai finito.
