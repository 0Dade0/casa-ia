"""Prove delle offerte: siti e Anthropic finti, nessuna richiesta vera."""
from datetime import timedelta
import html
import json
import logging

from aiohttp import web
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.util import dt as dt_util

from custom_components.casa_ia import offerte as off

from .test_casa_ia import _avvia

URL = "/api/casa_ia/offerte"
COLA = {"id": "p1", "nome": "Coca-Cola Zero lattine", "marca": "Coca-Cola", "variante": "Zero", "categoria": "Bevande", "tipo": "cola in lattina",
        "base": "l", "solo_marca": True, "obiettivo": 2.2, "pagato": 2.33}
TONNO = {"id": "p2", "nome": "Filetti di tonno", "marca": "Conad", "base": "kg", "solo_marca": False, "obiettivo": 18, "approvati": ["Rio Mare Tonno filetti"]}


def _r(**k):
    return {"id": "p1", "nome": "Coca-Cola Zero", "marca": "Coca-Cola", "formato": "10 x 330 ml", "prezzo": 6.6, "prezzo_prima": 7.69, "carta": False,
            "stesso": True, "pagina": 3, "n": 0, **k}


@pytest.fixture
async def mondo(hass, aiohttp_server, socket_enabled, monkeypatch):
    await hass.config.async_set_time_zone("Europe/Rome")
    oggi = dt_util.now()
    ms = lambda g: int((oggi + timedelta(days=g)).timestamp() * 1000)  # noqa: E731
    monkeypatch.setitem(off.BASE, "conad", "conad-superstore-via-di-prova-1")
    w = {"chieste": [], "conad": [_r()], "lidl": [], "giu": set(), "uso": {"input_tokens": 60000, "output_tokens": 1000}, "stop": "end_turn", "ms": ms, "web": {}, "pagine": {}}

    async def prendi(self, url, massimo=0):
        if any(g in url for g in w["giu"]):
            raise off.Fonte("il sito ha risposto 503")
        if url.startswith(off.CONAD):
            v = [{"validFrom": ms(-1), "validTo": ms(5), "pdfUrl": off.CONAD_PDF + "a.pdf?_u=1", "feTitle": "BUONO"},
                 {"validFrom": ms(-300), "validTo": ms(300), "pdfUrl": off.CONAD_PDF + "manuale.pdf"},
                 {"validFrom": ms(-20), "validTo": ms(-3), "pdfUrl": off.CONAD_PDF + "vecchio.pdf"},
                 {"validFrom": ms(-1), "validTo": ms(5), "pdfUrl": "https://altro.example/x.pdf"}]
            return f'<div data-flyers="{html.escape(json.dumps(v))}">'.encode()
        if url.startswith(off.CONAD_PDF):
            return b"%PDF-1.5 finto"
        if url == off.LIDL_MAPPA:
            a, s, _ = oggi.date().isocalendar()
            return f"<loc>{off.LIDL}offerte-kw-{s:02d}-{a % 100:02d}/a1</loc><loc>{off.LIDL}parkside-kw-{s:02d}-{a % 100:02d}/a2</loc><loc>{off.LIDL}offerte-kw-01-20/a3</loc>".encode()
        p = {"fullTitle": "RIO MARE Tonno filetti", "price": {"price": 2.0, "oldPrice": 3.0, "packaging": {"text": "200 g confezione"}}, "storeStartDate": ms(-1) / 1000, "storeEndDate": ms(4) / 1000}
        return f'<div data-grid-data="{html.escape(json.dumps(p))}">'.encode()

    async def ia(req):
        c = await req.json()
        w["chieste"].append(c)
        if "tools" in c:
            return web.json_response(w["web"])
        tipo = "conad" if c["messages"][0]["content"][0]["type"] == "document" else "lidl"
        return web.json_response({"stop_reason": w["stop"], "usage": w["uso"], "content": [{"type": "text", "text": json.dumps({"offerte": w[tipo]})}]})

    async def pagina(self, url):
        if url not in w["pagine"]:
            raise off.Fonte("no")
        return w["pagine"][url]

    monkeypatch.setattr(off.Offerte, "_pagina_negozio", pagina)
    app = web.Application(client_max_size=64 * 1024 * 1024)
    app.router.add_post("/v1/messages", ia)
    s = await aiohttp_server(app)
    monkeypatch.setattr(off, "INDIRIZZO", str(s.make_url("/v1/messages")))
    monkeypatch.setattr(off.Offerte, "_prendi", prendi)
    return w


async def _giro(hass):
    o = hass.data[off.DATI]
    if o._lavoro:
        await o._lavoro
    await hass.async_block_till_done()
    return o


async def test_giro_completo(hass, hass_client, mondo, caplog):
    caplog.set_level(logging.DEBUG)
    N = async_mock_service(hass, "notify", "mobile_app_davide")
    mondo["lidl"] = [_r(id="p2", nome="altro", marca="Rio Mare", stesso=False, prezzo=0.01, n=1), _r(id="p9", n=1), _r(id="p2", n=99)]
    await _avvia(hass)
    c = await hass_client()
    j = await (await c.get(URL)).json()
    assert j["cfg"]["attivo"] is False and j["telefoni"] == ["mobile_app_davide"]
    r = await c.post(URL, json={"attivo": True, "ora": "07:30", "notifica": "mobile_app_davide", "tetto": 5, "prodotti": [COLA, TONNO], "cerca": True})
    assert r.status == 200
    await _giro(hass)
    j = await (await c.get(URL)).json()
    assert [f["ok"] for f in j["fonti"]] == [True, True, False], j["fonti"]
    O = {o["id"]: o for o in j["offerte"]}
    assert O["p1"]["unitario"] == 2.0 and O["p1"]["sotto"] and O["p1"]["fonte"] == "BUONO, pag. 3"
    # Lidl: prezzo e formato della pagina, non quelli della risposta
    assert O["p2"]["prezzo"] == 2.0 and O["p2"]["unitario"] == 10 and O["p2"]["nome"] == "RIO MARE Tonno filetti"
    assert len(j["offerte"]) == 2 and j["costo_mese"] == pytest.approx(2 * (.006 + .0005))
    assert len(mondo["chieste"]) == 2 and "2.33" not in json.dumps(mondo["chieste"]) and "2.2" not in json.dumps(mondo["chieste"][0]["messages"])
    # la Coca-Cola è sotto obiettivo; il tonno di altra marca non è approvato con quel nome
    assert len(N) == 1 and "Coca-Cola Zero lattine: 6,60 € (2,00 €/l) da Conad" in N[0].data["message"] and "tonno" not in N[0].data["message"]
    # stesso giorno, stesso elenco: niente nuove letture né nuovi avvisi
    await c.post(URL, json={"cerca": True})
    await _giro(hass)
    assert len(mondo["chieste"]) == 2 and len(N) == 1
    nostri = " ".join(r.getMessage() for r in caplog.records if "casa_ia" in r.name)
    assert "Coca" not in nostri and "sk-ant" not in caplog.text


async def test_qualita_approvata(hass, mondo):
    N = async_mock_service(hass, "notify", "mobile_app_x")
    mondo["conad"], mondo["lidl"] = [], [_r(id="p2", marca="", stesso=False, n=1)]
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"notifica": "mobile_app_x", "prodotti": [{**TONNO, "approvati": []}]})
    o.cerca(); await _giro(hass)
    assert not N and len(o.stato()["offerte"]) == 1
    await o.imposta({"prodotti": [{**TONNO, "approvati": ["RIO MARE Tonno filetti"]}]})
    o.cerca(); await _giro(hass)
    assert len(N) == 1


async def test_solo_marca_scarta_le_altre(hass, mondo):
    mondo["conad"] = [_r(nome="Cola Zero", marca="Blues", stesso=False)]
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"prodotti": [COLA]})
    o.cerca(); await _giro(hass)
    assert o.stato()["offerte"] == []


async def test_fonte_giu_e_risposta_monca(hass, mondo):
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"prodotti": [COLA]})
    mondo["giu"].add("conad.it")
    o.cerca(); await _giro(hass)
    assert [f["ok"] for f in o.stato()["fonti"]] == [False, True, False]
    mondo["giu"].clear(); mondo["stop"] = "max_tokens"
    o.cerca(); await _giro(hass)
    assert "incompleta" in o.stato()["fonti"][0]["testo"] and not o.stato()["offerte"]


async def test_tetto(hass, mondo):
    N = async_mock_service(hass, "notify", "mobile_app_x")
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"prodotti": [COLA], "tetto": 1, "speso": 1.2, "notifica": "mobile_app_x"})
    o.cerca(); await _giro(hass); o.cerca(); await _giro(hass)
    assert not mondo["chieste"] and len(N) == 1 and "tetto" in N[0].data["title"]


async def test_ogni_giorno_e_si_ferma(hass, mondo, freezer):
    freezer.move_to("2027-01-04 05:00:00+00:00")
    e = await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"attivo": True, "ora": "07:30", "prodotti": [COLA]})
    assert o._lavoro is None
    freezer.move_to("2027-01-04 06:30:18+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert o._lavoro is not None
    await _giro(hass)
    assert o.d["ultimo"].startswith("2027-01-04T07:30")
    assert await hass.config_entries.async_unload(e.entry_id)
    assert off.DATI not in hass.data
    o._lavoro = None
    freezer.move_to("2027-01-05 06:30:18+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert o._lavoro is None


async def test_se_le_offerte_si_rompono_le_schede_vanno(hass, hass_client, monkeypatch):
    async def rotto(*a):
        raise RuntimeError("segreto")
    monkeypatch.setattr(off, "accendi", rotto)
    await _avvia(hass)
    c = await hass_client()
    assert (await c.post("/api/casa_ia/messaggi", json={"x": 1})).status == 400


async def test_senza_accesso(hass, hass_client_no_auth, mondo):
    await _avvia(hass)
    c = await hass_client_no_auth()
    assert (await c.get(URL)).status == 401 and (await c.post(URL, json={})).status == 401


def test_configurazione_sporca():
    c = off.pulisci_cfg(off.BASE, {"ora": "25:99", "notifica": "shell_command.x", "conad": "../../x", "tetto": -1, "attivo": "si",
                                   "prodotti": [{"id": "../a", "nome": "x"}, {"id": "ok", "nome": "y" * 500, "obiettivo": True}, 3]})
    assert {k: c[k] for k in ("ora", "notifica", "conad", "tetto", "attivo")} == {k: off.BASE[k] for k in ("ora", "notifica", "conad", "tetto", "attivo")}
    assert len(c["prodotti"]) == 1 and len(c["prodotti"][0]["nome"]) == 90 and c["prodotti"][0]["obiettivo"] is None
    assert off.costo({"input_tokens": 200000}) == pytest.approx(.1)


def _web(*O, urls=None):
    return {"stop_reason": "end_turn", "usage": {"input_tokens": 20000, "output_tokens": 400, "server_tool_use": {"web_search_requests": 2}}, "content": [
        {"type": "web_search_tool_result", "content": [{"url": u} for u in (urls or [o["url"] for o in O])]}, {"type": "text", "text": "Ecco: "},
        {"type": "text", "text": json.dumps({"offerte": O})}]}


def _ld(nome, prezzo, **k):
    return '<script type="application/ld+json">' + json.dumps({"@graph": [{"@type": "Product", "name": nome, "offers": {"@type": "Offer", "price": prezzo, "priceCurrency": "EUR", **k}}]}) + "</script>"


async def test_negozi_online(hass, mondo, freezer):
    freezer.move_to("2027-01-04 09:00:00+00:00")
    N = async_mock_service(hass, "notify", "mobile_app_x")
    mondo["conad"] = []
    b = {"nome": "Coca-Cola Zero", "marca": "Coca-Cola", "formato": "24 x 33 cl", "prezzo": 1, "stesso": True, "spedizione": 4.9, "gratis_da": 49}
    U = [f"https://www.negozio{i}.it/p" for i in range(6)]
    mondo["web"] = _web({**b, "url": U[0]}, {**b, "url": U[1]}, {**b, "url": U[2]}, {**b, "url": "https://inventato.it/p"}, urls=U)
    mondo["pagine"] = {U[0]: _ld("Coca Cola Zero 24 lattine 33cl", "11,90"), U[1]: _ld("Coca Cola Zero 24x33cl", 9, availability="https://schema.org/OutOfStock")}
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"notifica": "mobile_app_x", "soglia_perc": 5, "soglia_euro": 1, "prodotti": [{**COLA, "online": True}]})
    o.cerca(); await _giro(hass)
    O = o.stato()["offerte"]
    assert [x["sito"] for x in O] == ["negozio0.it", "negozio2.it"]  # finito e indirizzo inventato scartati
    assert O[0]["verificato"] and O[0]["prezzo"] == 11.9 and O[0]["unitario"] == pytest.approx(1.5025, abs=1e-3)
    assert O[0]["unitario_spedito"] == pytest.approx(16.8 / 7.92, abs=1e-3) and O[0]["sotto"]
    assert not O[1]["verificato"] and not O[1]["sotto"]  # prezzo non riletto: mai avvisato
    assert len(N) == 1 and "2,12 €/l) su negozio0.it, spedizione compresa" in N[0].data["message"]
    assert o.mese() == pytest.approx(3 * (.0022 + .02) + .0065, abs=1e-4)  # ricerca, più due negozi con la spedizione da trovare
    n = len(mondo["chieste"])
    freezer.tick(86400); o.cerca(); await _giro(hass)
    assert sum("tools" in c for c in mondo["chieste"][n:]) == 0 and len(N) == 1
    freezer.tick(7 * 86400); o.cerca(); await _giro(hass)
    assert sum("tools" in c for c in mondo["chieste"][n:]) == 1 and len(N) == 1
    # la spedizione corretta a mano vale più di quella trovata
    await o.imposta({"spedizioni": {"negozio0.it": {"costo": 9.9, "gratis_da": None}}})
    assert not o.stato()["offerte"][0]["sotto"]


async def test_mai_indirizzi_di_casa(hass, mondo, monkeypatch):
    monkeypatch.undo()
    o = off.Offerte(hass, lambda h: "x")
    for u in ("http://negozio.it/", "https://192.168.1.30/", "https://192.168.1.30:8123/", "https://localhost/", "https://homeassistant/", "https://a:b@negozio.it/"):
        with pytest.raises(off.Fonte):
            await o._pagina_negozio(u)


def test_pagina_negozio():
    assert off.prodotto_pagina(_ld("X", 3) + _ld("Y", 4)) is None
    assert off.prodotto_pagina(_ld("X", 3, priceCurrency="USD")) is None
    assert off.prodotto_pagina("<html>") is None
    assert off.formato_credibile("24 x 33 cl", "24x Coca 33 cl") and not off.formato_credibile("24 x 33 cl", "Coca Cola Zero 33 cl")


def test_formato():
    for t, v in {"10 x 330 ml": (3.3, "l"), "Al kg": (1, "kg"), "2x 200 g": (.4, "kg"), "0,75 l bottglia": (.75, "l"), "250 g x2": (.5, "kg"), "3 pz": (3, "pz")}.items():
        q, b = off.formato(t)
        assert (round(q, 6), b) == v, t
    assert off.formato("0.5 confezione") is None and off.formato("") is None


async def test_credito_in_home(hass, mondo):
    from homeassistant.setup import async_setup_component
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"prodotti": [COLA]})
    o.cerca(); await _giro(hass)  # senza aiutante: nessun errore, il costo resta da scalare
    assert o.stato()["fonti"][0]["ok"] and o.d["da_scalare"] == pytest.approx(.013)
    assert await async_setup_component(hass, "input_number", {"input_number": {"claude_credito": {"min": 0, "max": 1000, "step": .0001, "initial": 4}}})
    await o._invia({"messages": [{"content": [{"type": "x"}]}]})
    assert float(hass.states.get(off.CREDITO).state) == pytest.approx(4 - .0195) and o.d["da_scalare"] == 0
    o.d["da_scalare"] = 9
    await o._scala()
    assert float(hass.states.get(off.CREDITO).state) == 0


async def test_scheda_prodotto(hass, hass_client, mondo):
    v = {"kj": 1500, "grassi": 2, "saturi": .5, "zuccheri": 3.5, "fibre": None, "proteine": 13, "sale": .01}
    x = {"url": "https://produttore.it/pasta", "nome": "Penne", "marca": "Prova", "variante": "", "contenuto": "500 g", "pezzi": None, "ean": "8003170080218",
         "ingredienti": "Semola di grano duro, acqua", "additivi": [], "bio": False, "nutriscore": None, "per100": v, "residuo": None, "sorgente": None, "altro": "x"}
    finti = [x, {**x, "url": "https://negozio.it/p", "ingredienti": "Semola e uova"}, {**x, "url": "https://inventato.it/"}, {**x, "url": "https://www.amazon.it/x"}]
    mondo["web"] = {"stop_reason": "end_turn", "usage": {"input_tokens": 30000, "output_tokens": 600, "server_tool_use": {"web_search_requests": 1}}, "content": [
        {"type": "web_search_tool_result", "content": [{"url": finti[i]["url"]} for i in (0, 1, 3)]}, {"type": "text", "text": "Ecco " + json.dumps({"prodotti": finti})}]}
    pag = "<p>Ingredienti: <b>Semola</b> di grano duro, acqua.</p><td>1500 kJ</td><td>2,0</td><td>0,5</td><td>3,5</td><td>13</td><td>0,01</td>"
    mondo["pagine"] = {u["url"]: pag for u in finti}
    await _avvia(hass)
    c = await hass_client()
    prima = dict(hass.data[off.DATI].d["cfg"])
    j = await (await c.post(URL, json={"scheda": {"nome": "Penne", "marca": "Prova", "segreto": "no"}, "attivo": True})).json()
    P = j["scheda"]["prodotti"]
    assert [(p["sito"], p["riletto"]) for p in P] == [("produttore.it", True), ("negozio.it", False), ("amazon.it", False)] and "altro" not in P[0]
    assert j["scheda"]["costo"] == pytest.approx(.0133) and j["costo_mese"] == pytest.approx(.0133)
    assert hass.data[off.DATI].d["cfg"] == prima and "segreto" not in json.dumps(mondo["chieste"])
    # un valore che nella pagina non c'è: non riletto
    assert not off.riletta(pag, {**P[0], "per100": {**v, "sale": 9}})
    for s in ({}, "x", {"nome": " "}):
        assert (await (await c.post(URL, json={"scheda": s})).json())["scheda"]["errore"]
    hass.data[off.DATI].d["cfg"]["tetto"] = 0
    assert (await (await c.post(URL, json={"scheda": {"nome": "Penne"}})).json())["scheda"] == {"errore": "tetto mensile IA raggiunto"}


FISSE = {
    "salmone": [{"n": "Selvaggio", "m": "ob", "si": ["selvagg", "wild", "sockeye"], "no": ["allevat", "norveg"]}],
    "cola": [{"n": "Zero zuccheri", "m": "ob", "si": ["zero ", "senza zuccher"], "no": ["light"], "assente": True}, {"n": "Senza caffeina", "m": "no", "si": ["senza caffeina"], "no": []}],
}


@pytest.mark.parametrize(("quale", "nome", "atteso"), [
    ("salmone", "Salmone norvegese affumicato", "no"), ("salmone", "Salmone selvaggio Sockeye", "si"), ("salmone", "Salmone affumicato", "boh"),
    ("salmone", "Salmone non selvaggio", "boh"), ("salmone", "Salmone selvaggio o norvegese", "boh"),
    ("cola", "Coca-Cola 24 lattine", "no"), ("cola", "Coca-Cola Zero Zuccheri", "si"), ("cola", "Coca-Cola Light", "no"), ("cola", "Coca-Cola Zero senza caffeina", "no"), ("cola", "Coca-Cola Zerottina", "no"),
])
def test_tipologia(quale, nome, atteso):
    p = off.pulisci_cfg(off.BASE, {"prodotti": [{"id": "a", "nome": "x", "fisse": FISSE[quale]}]})["prodotti"][0]
    o = {"marca": "Prova", "nome": nome, "formato": "100 g"}
    assert off.tipologia(o, p) == atteso
    assert off.tipologia(o, {**p, "visti": [off.pul("Prova " + nome)]}) == "si" and off.tipologia(o, {**p, "scartati": [off.pul("Prova " + nome)]}) == "no"


async def test_caratteristiche_fisse(hass, mondo):
    """Un altro tipo di prodotto non è mai sotto obiettivo e non avvisa, e cambiare le caratteristiche non fa ripagare i volantini."""
    N = async_mock_service(hass, "notify", "mobile_app_x")
    mondo["conad"] = [_r(nome="Coca-Cola", prezzo=5)]  # l'IA sbaglia: dice «stesso», ma è quella normale
    await _avvia(hass)
    o = hass.data[off.DATI]
    await o.imposta({"notifica": "mobile_app_x", "prodotti": [{**COLA, "fisse": FISSE["cola"]}]})
    o.cerca(); await _giro(hass)
    assert not N and not o.stato()["offerte"][0]["sotto"] and "0 sui tuoi prodotti" in o.d["fonti"][0]["testo"]
    assert '"obbligatorie": ["Zero zuccheri"], "escluse": ["Senza caffeina"]' in mondo["chieste"][0]["messages"][0]["content"][-1]["text"]
    n = len(mondo["chieste"])
    await o.imposta({"prodotti": [{**COLA, "fisse": []}]})
    o.cerca(); await _giro(hass)
    assert len(mondo["chieste"]) == n and len(N) == 1


def test_fisse_sporche():
    p = off.pulisci_cfg(off.BASE, {"prodotti": [{"id": "a", "nome": "x", "visti": "no", "fisse": [3, {"m": "ob", "si": []}, {"m": "boh", "si": ["a"]}, {"n": 5, "m": "ob", "si": ["Àb ", 4], "no": None}]}]})["prodotti"][0]
    assert p["visti"] == [] and p["fisse"] == [{"n": "5", "m": "ob", "si": ["ab "], "no": [], "assente": False, "vince": False}]


def _o(**k):
    return {"id": "p1", "nome": "Coca-Cola Zero lattina", "marca": "Coca-Cola", "formato": "24 x 33 cl", "prezzo": 14.0, "unitario": 14 / 7.92, "base": "l", "stesso": True,
            "negozio": "online", "sito": "n.it", "spedizione": 0, "gratis_da": None, "verificato": True, "dal": "2026-01-01", "al": "2027-12-31", **k}


def test_conviene_rispetto_a_quanto_pago():
    p = off.pulisci_cfg(off.BASE, {"prodotti": [{**COLA, "obiettivo": None}]})["prodotti"][0]
    v = lambda o, sped=None, **c: off.conviene(o, {"p1": p}, "2026-12-31", c, sped)  # noqa: E731
    # in negozio 24 lattine a 2,33 €/l costano 18,45 €
    assert v(_o()) and v(_o(spedizione=2)) and not v(_o(spedizione=3)) and not v(_o(spedizione=None))
    assert v(_o(spedizione=3), soglia_perc=5, soglia_euro=1)
    assert not v(_o(), {"n.it": {"fasce": [{"fino_kg": 5, "costo": 1}, {"fino_kg": 20, "costo": 9}], "gratis_da": None, "riletto": True}})  # pesa 8,5 kg
    assert v(_o(), {"n.it": {"fasce": [{"fino_kg": 20, "costo": 9}], "gratis_da": 10, "riletto": True}})
    assert not v(_o(), {"n.it": {"costo": 0, "fasce": [], "gratis_da": None, "riletto": False}})  # letta solo dall'IA: non avvisa
    n = {"negozio": "conad", "prezzo": 7.6, "unitario": 7.6 / 3.3}
    assert v(_o(**n)) and not v(_o(**{**n, "negozio": "lidl"})) and v(_o(**{**n, "negozio": "lidl"}), abituale="lidl")
    assert not v(_o(**{**n, "prezzo": 7.69, "unitario": 2.3303}))


async def test_spedizioni_dal_sito(hass, mondo, freezer):
    freezer.move_to("2027-01-04 09:00:00+00:00")
    N = async_mock_service(hass, "notify", "mobile_app_x")
    mondo["conad"] = []
    b = {"nome": "Coca-Cola Zero 24 lattine", "marca": "Coca-Cola", "formato": "24 x 33 cl", "prezzo": 14, "stesso": True, "spedizione": None, "gratis_da": None}
    mondo["web"] = _web({**b, "url": "https://www.buono.it/p"}, {**b, "url": "https://www.caro.it/p", "prezzo": 18})
    mondo["pagine"] = {"https://www.buono.it/p": _ld(b["nome"], 14), "https://www.caro.it/p": _ld(b["nome"], 18), "https://www.buono.it/": '<a href="/info">Spese di <b>spedizione</b></a><a href="https://altro.it/spedizioni">x</a>',
                       "https://www.buono.it/info": "<p>Spedizione in Italia: 1,90 € fino a 30 kg. Gratis da 49 €</p>"}
    risposta = {"trovato": True, "url": "x", "fasce": [{"fino_kg": 30, "costo": 1.9}], "gratis_da": 49, "nota": ""}
    vere = off.Offerte._invia

    async def invia(self, corpo):
        if corpo["system"] != off.REGOLE_SPED:
            return await vere(self, corpo)
        mondo["chieste"].append(corpo)
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(risposta)}]}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(off.Offerte, "_invia", invia)
        await _avvia(hass)
        o = hass.data[off.DATI]
        await o.imposta({"notifica": "mobile_app_x", "prodotti": [{**COLA, "obiettivo": None, "online": True}]})
        o.cerca(); await _giro(hass)
        s = o.stato()
        assert list(s["siti"]) == ["buono.it"] and s["siti"]["buono.it"]["riletto"] and s["siti"]["buono.it"]["url"] == "https://www.buono.it/info"  # caro.it non può convenire: non si cerca
        assert [x["sotto"] for x in s["offerte"]] == [True, False] and len(N) == 1 and "buono.it" in N[0].data["message"]
        n = len(mondo["chieste"])
        freezer.tick(86400); o.cerca(); await _giro(hass)
        assert len(mondo["chieste"]) == n
        # non pubblicata: si riprova dopo un mese, non ogni giorno
        o.d["siti"].clear(); risposta["trovato"] = False
        o.cerca(); await _giro(hass)
        assert o.d["siti"]["buono.it"] == {"trovato": False, "letto": "2027-01-05"} and not any(x["sotto"] for x in o.stato()["offerte"])


def test_spedizione_pulita():
    f = lambda **k: off.spedizione_pulita({"trovato": True, "fasce": [{"fino_kg": None, "costo": 6.9}], "gratis_da": 60, **k}, "Costo 6,90 € gratis sopra 60 euro")  # noqa: E731
    assert f()["riletto"] and f()["costo"] == 6.9 and not f(gratis_da=59)["riletto"]
    assert f(fasce=[3, {"costo": "x"}], gratis_da=None) is None and off.spedizione_pulita([], "") is None
