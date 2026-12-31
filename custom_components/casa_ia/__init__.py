"""Casa IA: le schede di Casa Panel usano la chiave Anthropic già in Home Assistant.

Regola: domande, risposte e documenti non si scrivono mai nei log e non si salvano.
"""
from __future__ import annotations

import json
import logging

import aiohttp
from aiohttp import web

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.helpers.typing import ConfigType

from .const import CAMPI, DOMAIN, INDIRIZZO, INTESTAZIONI, MAX_CORPO, MAX_TOKEN

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    hass.http.register_view(Messaggi(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    # le offerte del Carrello sono a parte: se non partono, le schede funzionano lo stesso
    try:
        from .offerte import accendi  # noqa: PLC0415

        await accendi(hass, chiave)
    except Exception as e:  # noqa: BLE001
        _LOGGER.warning("Offerte del Carrello non avviate (%s)", type(e).__name__)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    try:
        from .offerte import spegni  # noqa: PLC0415

        spegni(hass)
    except Exception as e:  # noqa: BLE001
        _LOGGER.warning("Offerte del Carrello non fermate (%s)", type(e).__name__)
    return True


@callback
def chiave(hass: HomeAssistant) -> str | None:
    """La chiave dell'integrazione Anthropic, preferendo una voce già caricata."""
    voci = [e for e in hass.config_entries.async_entries("anthropic") if not e.disabled_by and e.data.get(CONF_API_KEY)]
    voci.sort(key=lambda e: e.state is not ConfigEntryState.LOADED)
    return voci[0].data[CONF_API_KEY] if voci else None


def controlla(corpo: bytes) -> dict | None:
    """Accetta solo richieste come quelle delle schede."""
    try:
        d = json.loads(corpo)
    except ValueError:
        return None
    if not isinstance(d, dict) or set(d) - CAMPI or not isinstance(d.get("messages"), list):
        return None
    if not isinstance(d.get("model"), str) or not d["model"].startswith("claude-"):
        return None
    n = d.get("max_tokens")
    if type(n) is not int or not 0 < n <= MAX_TOKEN:
        return None
    return {**d, "stream": True}


class Messaggi(HomeAssistantView):
    """Inoltra una richiesta ad Anthropic e rimanda la risposta man mano che arriva."""

    url = "/api/casa_ia/messaggi"
    name = "api:casa_ia:messaggi"

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def _errore(self, stato: int, tipo: str, testo: str, http: int = 502) -> web.Response:
        # "stato" è quello di Anthropic: non si usa come codice HTTP, perché un 401 qui sembrerebbe un accesso fallito a HA
        return self.json({"stato": stato, "error": {"type": tipo, "message": testo}}, http)

    async def post(self, request: web.Request) -> web.StreamResponse:
        if not self.hass.config_entries.async_loaded_entries(DOMAIN):
            return self._errore(0, DOMAIN, "l'integrazione Casa IA non è attiva in Home Assistant", 503)
        k = chiave(self.hass)
        if not k:
            return self._errore(0, DOMAIN, "manca l'integrazione Anthropic in Home Assistant", 503)
        corpo = bytearray()
        async for pezzo in request.content.iter_chunked(65536):
            corpo += pezzo
            if len(corpo) > MAX_CORPO:
                return self._errore(413, DOMAIN, "", 413)
        dati = await self.hass.async_add_executor_job(controlla, bytes(corpo))
        del corpo
        if dati is None:
            return self._errore(0, DOMAIN, "richiesta non valida", 400)

        uscita: web.StreamResponse | None = None
        try:
            async with async_get_clientsession(self.hass).post(
                INDIRIZZO,
                json=dati,
                headers={**INTESTAZIONI, "x-api-key": k},
                timeout=aiohttp.ClientTimeout(total=None, sock_connect=20, sock_read=120),
            ) as r:
                if r.status != 200:
                    try:
                        e = (await r.json(content_type=None))["error"]
                        return self._errore(r.status, str(e.get("type", "")), str(e.get("message", ""))[:300])
                    except (ValueError, KeyError, TypeError, AttributeError):
                        return self._errore(r.status, "", "")
                uscita = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-store", "X-Accel-Buffering": "no"})
                await uscita.prepare(request)
                async for pezzo in r.content.iter_any():
                    await uscita.write(pezzo)
                await uscita.write_eof()
                return uscita
        except (aiohttp.ClientError, TimeoutError, ConnectionError):
            # pagina chiusa, Annulla o rete caduta: uscendo si chiude anche la richiesta ad Anthropic
            if uscita is not None:
                if request.transport is not None:
                    request.transport.close()
                return uscita
            return self._errore(0, DOMAIN, "Home Assistant non raggiunge Anthropic")
