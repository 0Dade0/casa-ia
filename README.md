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
- Accetta solo utenti collegati a Home Assistant.

## Installazione

1. Integrazione **Anthropic** già configurata.
2. HACS → tre puntini → Archivi digitali personalizzati → `https://github.com/0Dade0/casa-ia`, tipo Integrazione → Scarica.
3. Riavvia Home Assistant.
4. Impostazioni → Dispositivi e servizi → Aggiungi integrazione → **Casa IA**.
