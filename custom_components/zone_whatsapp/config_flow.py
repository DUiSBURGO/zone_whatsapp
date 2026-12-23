import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import DOMAIN


def build_schema(defaults=None):
    d = defaults or {}
    return vol.Schema(
        {
            vol.Required("person", default=d.get("person")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="person")
            ),
            vol.Required("eigene_nummer", default=d.get("eigene_nummer", "")): selector.TextSelector(),
            vol.Required("empfaenger_nummer", default=d.get("empfaenger_nummer", "")): selector.TextSelector(),
            vol.Required("zone_1", default=d.get("zone_1")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
            vol.Required("nachricht_1", default=d.get("nachricht_1", "")): selector.TextSelector(),
            vol.Optional("zone_2", default=d.get("zone_2")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
            vol.Optional("nachricht_2", default=d.get("nachricht_2", "")): selector.TextSelector(),
            vol.Optional("zone_3", default=d.get("zone_3")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
            vol.Optional("nachricht_3", default=d.get("nachricht_3", "")): selector.TextSelector(),
            vol.Optional("zone_4", default=d.get("zone_4")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
            vol.Optional("nachricht_4", default=d.get("nachricht_4", "")): selector.TextSelector(),
            vol.Optional("verzoegerung_minuten", default=d.get("verzoegerung_minuten", 0)): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=60, step=1, unit_of_measurement="min")
            ),
            vol.Required("zuhause_zone", default=d.get("zuhause_zone", "zone.home")): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="zone")
            ),
        }
    )


class ZoneWhatsAppConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Zone WhatsApp", data=user_input)
        return self.async_show_form(step_id="user", data_schema=build_schema())

    @staticmethod
    def async_get_options_flow(config_entry):
        return ZoneWhatsAppOptionsFlow(config_entry)


class ZoneWhatsAppOptionsFlow(config_entries.OptionsFlow):
    def __init__(self, config_entry):
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        defaults = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=build_schema(defaults))
