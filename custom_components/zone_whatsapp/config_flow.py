import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import DOMAIN, lese_zonen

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


def entity(domain):
    return selector.EntitySelector(selector.EntitySelectorConfig(domain=domain))


def text(**config):
    return selector.TextSelector(selector.TextSelectorConfig(**config))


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
    land = selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=[{"value": v, "label": f"{n} ({v})"} for v, n in LAENDER],
            mode=selector.SelectSelectorMode.DROPDOWN,
        )
    )
    fields = {vol.Required("person"): entity("person")}
    for wer in NUMMERN:
        fields[vol.Required(f"{wer}_land", default="+49")] = land
        fields[vol.Required(f"{wer}_nummer")] = text(type=selector.TextSelectorType.TEL)
    fields[vol.Required("zuhause_zone", default="zone.home")] = entity("zone")
    return vol.Schema(fields)


def zone_schema(loeschbar):
    fields = {
        vol.Optional("name"): text(),
        vol.Required("zone"): entity("zone"),
        vol.Required("nachricht"): text(multiline=True),
        vol.Required("verzoegerung", default=0): selector.NumberSelector(
            selector.NumberSelectorConfig(min=0, max=60, step=1, unit_of_measurement="min")
        ),
    }
    if loeschbar:
        fields[vol.Optional("loeschen", default=False)] = selector.BooleanSelector()
    return vol.Schema(fields)


class Schritte:
    """Gemeinsame Schritte für Einrichtung und Bearbeiten."""

    _daten: dict
    _zonen: list
    _index = None

    def __getattr__(self, name):
        # Jede Zone bekommt ihren eigenen Menüpunkt: async_step_zone_0, _1, ...
        nummer = name.removeprefix("async_step_zone_")
        if nummer == name or not nummer.isdigit():
            raise AttributeError(name)

        async def oeffnen(user_input=None):
            self._index = int(nummer)
            return self._zone_formular()

        return oeffnen

    def _zonen_name(self, z):
        if z.get("name"):
            return z["name"]
        state = self.hass.states.get(z["zone"])
        return state.name if state else z["zone"]

    async def async_step_menu(self, user_input=None):
        punkte = {
            f"zone_{i}": f"📍 {self._zonen_name(z)} ({int(z.get('verzoegerung') or 0)} min)"
            for i, z in enumerate(self._zonen)
        }
        punkte["neu"] = "➕ Zone hinzufügen"
        punkte["kontakt"] = "👤 Person & Nummern"
        if self._zonen:
            punkte["speichern"] = "✅ Speichern"
        return self.async_show_menu(step_id="menu", menu_options=punkte)

    async def async_step_neu(self, user_input=None):
        self._index = None
        return self._zone_formular()

    def _zone_formular(self):
        neu = self._index is None
        werte = {} if neu else dict(self._zonen[self._index])
        if werte and not werte.get("name"):
            werte["name"] = self._zonen_name(werte)
        schema = self.add_suggested_values_to_schema(zone_schema(not neu), werte)
        titel = "Neue Zone" if neu else self._zonen_name(werte)
        return self.async_show_form(
            step_id="zone", data_schema=schema,
            description_placeholders={"titel": titel},
        )

    async def async_step_zone(self, user_input=None):
        if user_input.pop("loeschen", False):
            del self._zonen[self._index]
        elif self._index is None:
            self._zonen.append(user_input)
        else:
            self._zonen[self._index] = user_input
        return await self.async_step_menu()

    def _kontakt_formular(self, step_id):
        werte = dict(self._daten)
        for wer in NUMMERN:
            if voll := werte.get(f"{wer}_nummer"):
                werte[f"{wer}_land"], werte[f"{wer}_nummer"] = teile_nummer(voll)
        schema = self.add_suggested_values_to_schema(kontakt_schema(), werte)
        return self.async_show_form(step_id=step_id, data_schema=schema)

    def _kontakt_merken(self, user_input):
        for wer in NUMMERN:
            user_input[f"{wer}_nummer"] = volle_nummer(
                user_input.pop(f"{wer}_land"), user_input[f"{wer}_nummer"]
            )
        self._daten.update(user_input)

    async def async_step_kontakt(self, user_input=None):
        if user_input is None:
            return self._kontakt_formular("kontakt")
        self._kontakt_merken(user_input)
        return await self.async_step_menu()

    async def async_step_speichern(self, user_input=None):
        keys = ("person", "eigene_nummer", "empfaenger_nummer", "zuhause_zone")
        daten = {k: self._daten[k] for k in keys if k in self._daten}
        daten["zonen"] = self._zonen
        return self._speichern(daten)


class ZoneWhatsAppConfigFlow(Schritte, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is None:
            self._daten, self._zonen = {}, []
            return self._kontakt_formular("user")
        self._kontakt_merken(user_input)
        return await self.async_step_neu()

    def _speichern(self, daten):
        return self.async_create_entry(title="Zone WhatsApp", data=daten)

    @staticmethod
    def async_get_options_flow(config_entry):
        return ZoneWhatsAppOptionsFlow()


class ZoneWhatsAppOptionsFlow(Schritte, config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        self._daten = {**self.config_entry.data, **self.config_entry.options}
        self._zonen = lese_zonen(self._daten)
        return await self.async_step_menu()

    def _speichern(self, daten):
        self.hass.config_entries.async_update_entry(
            self.config_entry, data=daten, options={}
        )
        return self.async_create_entry(title="", data={})
