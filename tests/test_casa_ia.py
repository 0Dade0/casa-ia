"""Prove con un finto Anthropic: nessuna chiave e nessuna richiesta vera."""
import json
import logging

from aiohttp import web
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.setup import async_setup_component

URL = "/api/casa_ia/messaggi"
SEGRETO = "emoglobina-segreta"
CORPO = {"model": "claude-sonnet-5-6", "max_tokens": 32000, "stream": True, "fallbacks": "default", "system": "s",
         "messages": [{"role": "user", "content": SEGRETO}], "output_config": {"effort": "medium"}}


@pytest.fixture
async def finto(aiohttp_server, socket_enabled, monkeypatch):
    visto = {"stato": 200}

    async def h(req):
        visto["testate"], visto["corpo"] = dict(req.headers), await req.json()
        if visto["stato"] != 200:
            return web.json_response({"error": {"type": "x_error", "message": "messaggio"}}, status=visto["stato"])
        r = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await r.prepare(req)
        for i in range(3):
            await r.write(f"data: {{\"n\": {i}, \"t\": \"perché {SEGRETO}\"}}\n\n".encode())
        if visto.get("taglia"):
            req.transport.close()
        return r

    app = web.Application(client_max_size=64 * 1024 * 1024)
    app.router.add_post("/v1/messages", h)
    s = await aiohttp_server(app)
    monkeypatch.setattr("custom_components.casa_ia.INDIRIZZO", str(s.make_url("/v1/messages")))
    return visto


async def _avvia(hass, anthropic=True):
    assert await async_setup_component(hass, "http", {})
    if anthropic:
        MockConfigEntry(domain="anthropic", data={"api_key": "sk-ant-prova"}).add_to_hass(hass)
    e = MockConfigEntry(domain="casa_ia")
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def test_passa_tutto_e_non_scrive_nei_log(hass, hass_client, finto, caplog):
    caplog.set_level(logging.DEBUG)
    await _avvia(hass)
    assert "casa_ia" in hass.config.components
    r = await (await hass_client()).post(URL, json=CORPO)
    t = await r.text()
    assert r.status == 200 and t.count("data:") == 3 and "perché" in t
    assert finto["corpo"] == CORPO
    assert finto["testate"]["x-api-key"] == "sk-ant-prova"
    assert "sk-ant" not in t
    assert SEGRETO not in caplog.text and "sk-ant-prova" not in caplog.text


async def test_serve_accesso(hass, hass_client_no_auth, finto):
    await _avvia(hass)
    assert (await (await hass_client_no_auth()).post(URL, json=CORPO)).status == 401
    assert "corpo" not in finto


@pytest.mark.parametrize("stato", [401, 400, 429, 529])
async def test_errori_anthropic(hass, hass_client, finto, stato):
    await _avvia(hass)
    finto["stato"] = stato
    r = await (await hass_client()).post(URL, json=CORPO)
    assert r.status == 502
    assert await r.json() == {"stato": stato, "error": {"type": "x_error", "message": "messaggio"}}


@pytest.mark.parametrize("cambio", [{"tools": []}, {"model": "altro"}, {"max_tokens": 64000}, {"max_tokens": True}, {"messages": "x"}])
async def test_rifiuta(hass, hass_client, finto, cambio):
    await _avvia(hass)
    assert (await (await hass_client()).post(URL, json={**CORPO, **cambio})).status == 400
    assert "corpo" not in finto


async def test_file_grande(hass, hass_client, finto):
    await _avvia(hass)
    c = await hass_client()
    grande = {**CORPO, "messages": [{"role": "user", "content": "a" * 28_000_000}]}
    assert (await c.post(URL, json=grande)).status == 200
    grande["messages"][0]["content"] *= 2
    assert (await c.post(URL, json=grande)).status == 413


async def test_senza_anthropic(hass, hass_client, finto):
    await _avvia(hass, anthropic=False)
    r = await (await hass_client()).post(URL, json=CORPO)
    assert r.status == 503 and "Anthropic" in (await r.json())["error"]["message"]


async def test_integrazione_tolta(hass, hass_client, finto):
    e = await _avvia(hass)
    assert await hass.config_entries.async_unload(e.entry_id)
    assert (await (await hass_client()).post(URL, json=CORPO)).status == 503


async def test_risposta_troncata(hass, hass_client, finto):
    await _avvia(hass)
    finto["taglia"] = True
    with pytest.raises(Exception):
        await (await (await hass_client()).post(URL, json=CORPO)).read()


async def test_configurazione(hass):
    assert await async_setup_component(hass, "http", {})
    r = await hass.config_entries.flow.async_init("casa_ia", context={"source": "user"})
    assert r["type"] == "form"
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {})
    assert r["type"] == "create_entry"
