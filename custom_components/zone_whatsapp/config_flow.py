import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import DOMAIN


def entity(domain):
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


def build_schema():
    text = selector.TextSelector()
    fields = {
        vol.Required("person"): entity("person"),
        vol.Required("eigene_nummer"): text,
        vol.Required("empfaenger_nummer"): text,
        vol.Required("zone_1"): entity("zone"),
        vol.Required("nachricht_1"): text,
    }
    for i in (2, 3, 4):
        fields[vol.Optional(f"zone_{i}")] = entity("zone")
        fields[vol.Optional(f"nachricht_{i}")] = text
    fields[vol.Optional("verzoegerung_minuten", default=0)] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=60, step=1, unit_of_measurement="min")
    )
    fields[vol.Required("zuhause_zone", default="zone.home")] = entity("zone")
    return vol.Schema(fields)


class ZoneWhatsAppConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Zone WhatsApp", data=user_input)
        return self.async_show_form(step_id="user", data_schema=build_schema())

    @staticmethod
    def async_get_options_flow(config_entry):
        return ZoneWhatsAppOptionsFlow()


class ZoneWhatsAppOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)
        current = {**self.config_entry.data, **self.config_entry.options}
        schema = self.add_suggested_values_to_schema(build_schema(), current)
        return self.async_show_form(step_id="init", data_schema=schema)
