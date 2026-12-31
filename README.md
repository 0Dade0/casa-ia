# Casa IA

Integrazione per Home Assistant usata dalle schede di [Casa Panel](https://github.com/0Dade0/casa-panel).

Fa passare le richieste a Claude da Home Assistant, con la chiave già inserita nell'integrazione **Anthropic**:
la chiave non arriva mai al browser.

- Non crea entità, non comanda la casa, non offre strumenti all'IA.
- Non salva e non scrive nei log domande, risposte, foto o documenti.
- Accetta solo utenti collegati a Home Assistant.

## Installazione

1. Integrazione **Anthropic** già configurata.
2. HACS → tre puntini → Archivi digitali personalizzati → `https://github.com/0Dade0/casa-ia`, tipo Integrazione → Scarica.
3. Riavvia Home Assistant.
4. Impostazioni → Dispositivi e servizi → Aggiungi integrazione → **Casa IA**.
