"""Nessun dato da inserire: la chiave è quella dell'integrazione Anthropic."""
from __future__ import annotations

from homeassistant.config_entries import ConfigFlow

from .const import DOMAIN


class Flusso(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Casa IA", data={})
        return self.async_show_form(step_id="user")
