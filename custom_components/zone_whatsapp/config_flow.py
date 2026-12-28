import uuid

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.util import dt as dt_util

from .const import DOMAIN, lese_zonen, schutz, zonen_name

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
    fields[vol.Optional("empfaenger_person")] = entity("person")
    fields[vol.Required("zuhause_zone", default="zone.home")] = entity("zone")
    return vol.Schema(fields)


TAGE = [("0", "Montag"), ("1", "Dienstag"), ("2", "Mittwoch"), ("3", "Donnerstag"),
        ("4", "Freitag"), ("5", "Samstag"), ("6", "Sonntag")]
PLATZHALTER = "{zone}, {uhrzeit}, {fahrzeit}, {ankunft}, {name}"


def auswahl(paare, **config):
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[{"value": v, "label": n} for v, n in paare], **config))


def zahl(mini, maxi):
    return selector.NumberSelector(selector.NumberSelectorConfig(
        min=mini, max=maxi, step=1, unit_of_measurement="min"))


def zone_schema(loeschbar):
    fields = {
        vol.Optional("name"): text(),
        vol.Required("zone"): entity("zone"),
        vol.Required("ereignis", default="ankunft"): auswahl(
            [("ankunft", "Bei Ankunft"), ("verlassen", "Beim Verlassen")]),
        vol.Required("nachricht"): text(multiline=True),
        vol.Required("verzoegerung", default=0): zahl(0, 60),
        vol.Required("abstand", default=0): selector.NumberSelector(selector.NumberSelectorConfig(
            min=0, max=5000, step=50, unit_of_measurement="m", mode=selector.NumberSelectorMode.BOX)),
        vol.Optional("tage"): auswahl(TAGE, multiple=True),
        vol.Optional("von"): selector.TimeSelector(),
        vol.Optional("bis"): selector.TimeSelector(),
        vol.Optional("empfaenger"): text(multiple=True, type=selector.TextSelectorType.TEL),
    }
    if loeschbar:
        fields[vol.Optional("loeschen", default=False)] = selector.BooleanSelector()
    return vol.Schema(fields)


def meldung_schema(dienste):
    return vol.Schema({
        vol.Required("rueckfrage", default=False): selector.BooleanSelector(),
        vol.Optional("rueckfrage_dienst"): auswahl(
            [(d, d) for d in dienste], custom_value=True),
        vol.Required("rueckfrage_timeout", default=5): zahl(1, 60),
        vol.Required("bestaetigung", default="aus"): auswahl(
            [("aus", "Keine"), ("ha", "In Home Assistant"), ("push", "Push aufs Handy"), ("beides", "Beides")]),
        vol.Required("seitenleiste", default=True): selector.BooleanSelector(),
        vol.Required("heim_wlan", default=False): selector.BooleanSelector(),
        vol.Required("heim_zeit", default=False): selector.BooleanSelector(),
        vol.Optional("heim_ssid_sensor"): entity("sensor"),
        vol.Optional("heim_ssid"): text(),
        vol.Required("heim_minuten", default=20): zahl(1, 120),
        vol.Optional("gateway_sensor"): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["binary_sensor", "sensor"])),
        vol.Optional("fahrzeit_sensor"): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="sensor", device_class="duration")),
    })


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

    async def async_step_neu(self, user_input=None):
        self._index = None
        return self._zone_formular()

    def _zone_formular(self):
        neu = self._index is None
        werte = {} if neu else dict(self._zonen[self._index])
        titel = "Neue Zone" if neu else zonen_name(self.hass, werte)
        if not neu:
            werte["name"] = titel
        schema = self.add_suggested_values_to_schema(zone_schema(not neu), werte)
        return self.async_show_form(
            step_id="zone", data_schema=schema,
            description_placeholders={"titel": titel, "platzhalter": PLATZHALTER},
        )

    async def async_step_zone(self, user_input=None):
        if user_input.pop("loeschen", False):
            del self._zonen[self._index]
        else:
            user_input["empfaenger"] = [
                volle_nummer("+49", n)
                for n in user_input.get("empfaenger", []) if n.strip()
            ]
            if self._index is None:
                self._zonen.append({"id": uuid.uuid4().hex, **user_input})
            else:
                user_input["id"] = self._zonen[self._index]["id"]
                self._zonen[self._index] = user_input
        return await self._nach_zone()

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
        self._daten.pop("empfaenger_person", None)
        self._daten.update(user_input)

class ZoneWhatsAppConfigFlow(Schritte, config_entries.ConfigFlow, domain=DOMAIN):
    """Ersteinrichtung: erst Person und Nummern, dann die Zonen."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is None:
            self._daten, self._zonen = {}, []
            return self._kontakt_formular("user")
        self._kontakt_merken(user_input)
        return await self.async_step_neu()

    async def _nach_zone(self):
        return await self.async_step_weiter()

    async def async_step_weiter(self, user_input=None):
        return self.async_show_menu(step_id="weiter", menu_options={
            "neu": "➕ Weitere Zone", "fertig": "✅ Fertig"})

    async def async_step_fertig(self, user_input=None):
        return self.async_create_entry(
            title="Zone WhatsApp", data={**self._daten, "zonen": self._zonen})

    @staticmethod
    def async_get_options_flow(config_entry):
        return ZoneWhatsAppOptionsFlow()


class ZoneWhatsAppOptionsFlow(Schritte, config_entries.OptionsFlow):
    """Bearbeiten: drei Bereiche, jede Änderung wird sofort gespeichert."""

    def _laden(self):
        self._daten = {**self.config_entry.data, **self.config_entry.options}
        self._zonen = lese_zonen(self._daten)
        for art in ("wlan", "zeit"):
            self._daten[f"heim_{art}"] = schutz(self._daten, art)

    def _sichern(self):
        keys = ("person", "eigene_nummer", "empfaenger_nummer", "zuhause_zone",
                "rueckfrage", "rueckfrage_dienst", "rueckfrage_timeout", "fahrzeit_sensor", "seitenleiste", "bestaetigung", "empfaenger_person", "gateway_sensor", "heim_wlan", "heim_zeit", "heim_ssid_sensor", "heim_ssid", "heim_minuten")
        daten = {k: self._daten[k] for k in keys if k in self._daten}
        daten["zonen"] = self._zonen
        self.hass.config_entries.async_update_entry(
            self.config_entry, data=daten, options={})

    async def async_step_init(self, user_input=None):
        self._laden()
        return self.async_show_menu(step_id="init", menu_options={
            "person": "👤 Person", "zonen": "📍 Zonen",
            "benachrichtigung": "🔔 Benachrichtigung"})

    async def async_step_person(self, user_input=None):
        if user_input is None:
            return self._kontakt_formular("person")
        self._kontakt_merken(user_input)
        self._sichern()
        return await self.async_step_init()

    async def async_step_zonen(self, user_input=None):
        runtime = getattr(self.config_entry, "runtime_data", None)
        punkte = {}
        for i, z in enumerate(self._zonen):
            titel = f"📍 {zonen_name(self.hass, z)}"
            letzte = runtime.letzte.get(z["id"]) if runtime else None
            if letzte:
                zeit = dt_util.as_local(dt_util.parse_datetime(letzte["zeit"]))
                zeichen = "✅" if letzte["ergebnis"] == "gesendet" else "⚠️"
                titel += f" · {zeichen} {zeit:%d.%m. %H:%M}"
            punkte[f"zone_{i}"] = titel
        punkte["neu"] = "➕ Zone hinzufügen"
        punkte["init"] = "⬅️ Zurück"
        return self.async_show_menu(step_id="zonen", menu_options=punkte)

    async def _nach_zone(self):
        self._sichern()
        return await self.async_step_zonen()

    async def async_step_benachrichtigung(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input["heim_wlan"] and not (
                    user_input.get("heim_ssid_sensor") and user_input.get("heim_ssid")):
                errors["base"] = "wlan_fehlt"
            elif user_input["rueckfrage"] and not user_input.get("rueckfrage_dienst"):
                errors["rueckfrage_dienst"] = "dienst_fehlt"
            else:
                for key in ("rueckfrage_dienst", "fahrzeit_sensor", "gateway_sensor", "heim_ssid_sensor", "heim_ssid"):
                    self._daten.pop(key, None)
                self._daten.update(user_input)
                self._sichern()
                return await self.async_step_init()
        dienste = sorted(
            d for d in self.hass.services.async_services_for_domain("notify")
            if d.startswith("mobile_app_"))
        schema = self.add_suggested_values_to_schema(
            meldung_schema(dienste), user_input or self._daten)
        return self.async_show_form(
            step_id="benachrichtigung", data_schema=schema, errors=errors)
