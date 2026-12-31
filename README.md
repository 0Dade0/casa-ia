# Casa IA

Integrazione per Home Assistant usata dalle schede di [Casa Panel](https://github.com/0Dade0/casa-panel).

Fa passare le richieste a Claude da Home Assistant, con la chiave già inserita nell'integrazione **Anthropic**:
la chiave non arriva mai al browser.

- Non crea entità, non comanda la casa, non offre strumenti all'IA.
- Per le altre schede non salva e non scrive nei log domande, risposte, foto o documenti.
- Offerte per la scheda Carrello (dalla 1.1.0, spenta finché non la accendi dalla scheda): una volta al giorno legge i volantini
  pubblici di Conad (il punto vendita scelto) e Lidl, e una volta alla settimana per prodotto cerca nei negozi online.
  Per farlo salva in Home Assistant (`.storage/casa_ia_offerte`) i prodotti seguiti, i prezzi obiettivo, le offerte trovate e il costo del mese.
  Usa la chiave anche da sola, con il tetto mensile che imposti, e ne scala il costo dall'aiutante `input_number.claude_credito` se c'è; può mandare una notifica al giorno al telefono scelto. Non fa acquisti.
- Scheda di un prodotto (dalla 1.2.0): quando la scheda Carrello lo chiede, cerca sul web composizione, valori e formato di un prodotto fotografato
  e rimanda i dati con la pagina da cui vengono. La foto non passa da qui e non si salva niente, tranne il costo.
- Caratteristiche fisse (dalla 1.3.0): un'offerta è valida, e avvisa, solo se nel testo ci sono le caratteristiche obbligatorie del prodotto
  e nessuna di quelle escluse. Lo decide il codice sulle parole dell'offerta, non l'IA.
- Offerte che convengono (dalla 1.4.0): avvisa solo sotto il prezzo al litro o al kg che paghi già, spedizione compresa e oltre il risparmio minimo impostato.
  Le spese di spedizione le legge dal sito del negozio, solo se può convenire, e le ricontrolla dopo 90 giorni.
- Accetta solo utenti collegati a Home Assistant.

## Installazione

1. Integrazione **Anthropic** già configurata.
2. HACS → tre puntini → Archivi digitali personalizzati → `https://github.com/0Dade0/casa-ia`, tipo Integrazione → Scarica.
3. Riavvia Home Assistant.
4. Impostazioni → Dispositivi e servizi → Aggiungi integrazione → **Casa IA**.
