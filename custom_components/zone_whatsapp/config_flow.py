import voluptuous as vol

from homeassistant import config_entries
from homeassistant.data_entry_flow import section
from homeassistant.helpers import selector

from .const import DOMAIN

LAENDER = [
    ("+49", "🇩🇪 Deutschland"),
    ("+90", "🇹🇷 Türkei"),
    ("+48", "🇵🇱 Polen"),
    ("+39", "🇮🇹 Italien"),
    ("+43", "🇦🇹 Österreich"),
    ("+33", "🇫🇷 Frankreich"),
    ("+34", "🇪🇸 Spanien"),
    ("+44", "🇬🇧 England"),
    ("+31", "🇳🇱 Niederlande"),
    ("+41", "🇨🇭 Schweiz"),
]
NUMMERN = ("eigene", "empfaenger")


def land_selector():
    return selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[{"value": v, "label": f"{n} ({v})"} for v, n in LAENDER],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )


def entity(domain):
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


def volle_nummer(vorwahl, nummer):
    n = "".join(c for c in nummer if c.isdigit() or c == "+")
    if n.startswith("+"):
        return n
    if n.startswith("00"):
        return "+" + n[2:]
    if vorwahl != "+39":  # Italien behält die führende 0
        n = n.lstrip("0")
    return vorwahl + n


def teile_nummer(voll):
    for vorwahl, _ in LAENDER:
        if voll.startswith(vorwahl):
            return vorwahl, voll[len(vorwahl):]
    return "+49", voll


def kontakt_schema():
    tel = selector.TextSelector(
        selector.TextSelectorConfig(type=selector.TextSelectorType.TEL)
    )
    fields = {vol.Required("person"): entity("person")}
    for wer in NUMMERN:
        fields[vol.Required(f"{wer}_land", default="+49")] = land_selector()
        fields[vol.Required(f"{wer}_nummer")] = tel
    return vol.Schema(fields)


def zonen_schema():
    text = selector.TextSelector(selector.TextSelectorConfig(multiline=True))
    fields = {}
    for i in range(1, 5):
        marker = vol.Required if i == 1 else vol.Optional
        fields[vol.Required(f"zone_{i}")] = section(
            vol.Schema({marker(f"zone_{i}"): entity("zone"),
                        marker(f"nachricht_{i}"): text}),
            {"collapsed": i != 1},
        )
    fields[vol.Required("extras")] = section(
        vol.Schema({
            vol.Optional("verzoegerung_minuten", default=0): selector.NumberSelector(
                selector.NumberSelectorConfig(min=0, max=60, step=1, unit_of_measurement="min")
            ),
            vol.Required("zuhause_zone", default="zone.home"): entity("zone"),
        }),
        {"collapsed": True},
    )
    return vol.Schema(fields)


class Schritte:
    """Gemeinsame Schritte für Einrichtung und Bearbeiten."""

    _daten: dict
    _alt: dict

    async def _kontakt(self, step_id, user_input):
        if user_input is not None:
            for wer in NUMMERN:
                user_input[f"{wer}_nummer"] = volle_nummer(
                    user_input.pop(f"{wer}_land"), user_input[f"{wer}_nummer"]
                )
            self._daten = user_input
            return await self.async_step_zonen()
        werte = dict(self._alt)
        for wer in NUMMERN:
            if voll := werte.get(f"{wer}_nummer"):
                werte[f"{wer}_land"], werte[f"{wer}_nummer"] = teile_nummer(voll)
        schema = self.add_suggested_values_to_schema(kontakt_schema(), werte)
        return self.async_show_form(step_id=step_id, data_schema=schema)

    async def async_step_zonen(self, user_input=None):
        if user_input is not None:
            for teil in user_input.values():
                self._daten.update(teil)
            return self._speichern()
        werte = {}
        for i in range(1, 5):
            keys = (f"zone_{i}", f"nachricht_{i}")
            werte[f"zone_{i}"] = {k: self._alt[k] for k in keys if k in self._alt}
        keys = ("verzoegerung_minuten", "zuhause_zone")
        werte["extras"] = {k: self._alt[k] for k in keys if k in self._alt}
        schema = self.add_suggested_values_to_schema(zonen_schema(), werte)
        return self.async_show_form(step_id="zonen", data_schema=schema)


class ZoneWhatsAppConfigFlow(Schritte, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        self._alt = {}
        return await self._kontakt("user", user_input)

    def _speichern(self):
        return self.async_create_entry(title="Zone WhatsApp", data=self._daten)

    @staticmethod
    def async_get_options_flow(config_entry):
        return ZoneWhatsAppOptionsFlow()


class ZoneWhatsAppOptionsFlow(Schritte, config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        self._alt = {**self.config_entry.data, **self.config_entry.options}
        return await self._kontakt("init", user_input)

    def _speichern(self):
        self.hass.config_entries.async_update_entry(
            self.config_entry, data=self._daten, options={}
        )
        return self.async_create_entry(title="", data={})
