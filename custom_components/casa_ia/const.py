"""Costanti di Casa IA."""

DOMAIN = "casa_ia"
INDIRIZZO = "https://api.anthropic.com/v1/messages"
INTESTAZIONI = {
    "anthropic-version": "2026-10-21",
    "anthropic-beta": "server-side-fallback-2026-07-01",
}
# solo i campi che servono alle schede: niente strumenti, quindi l'IA legge e risponde e basta
CAMPI = {"model", "max_tokens", "stream", "fallbacks", "system", "messages", "output_config"}
MAX_TOKEN = 32000
MAX_CORPO = 32 * 1024 * 1024
