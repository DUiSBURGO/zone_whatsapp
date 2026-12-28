import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig

from .const import DOMAIN

URL = "zone-whatsapp"
STATIC = "/zone_whatsapp_static"
KEYS = ("person", "eigene_nummer", "empfaenger_nummer", "zuhause_zone", "rueckfrage",
        "rueckfrage_dienst", "rueckfrage_timeout", "fahrzeit_sensor", "seitenleiste", "bestaetigung", "empfaenger_person", "gateway_sensor", "heim_wlan", "heim_zeit", "heim_ssid_sensor", "heim_ssid", "heim_minuten", "zonen")


async def async_setup_panel(hass, entry):
    if not hass.data.get(f"{DOMAIN}_ws"):
        hass.data[f"{DOMAIN}_ws"] = True
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC, hass.config.path("custom_components", DOMAIN, "frontend"), False)])
        for cmd in (ws_get, ws_save, ws_action):
            websocket_api.async_register_command(hass, cmd)

    zeigen = {**entry.data, **entry.options}.get("seitenleiste", True)
    da = URL in hass.data.get("frontend_panels", {})
    if zeigen and not da:
        await panel_custom.async_register_panel(
            hass, frontend_url_path=URL, webcomponent_name="zone-whatsapp-panel",
            module_url=f"{STATIC}/panel.js?v=3.10.0", sidebar_title="Zone WhatsApp",
            sidebar_icon="mdi:map-marker-radius", require_admin=True)
    elif not zeigen and da:
        frontend.async_remove_panel(hass, URL)


def _entry(hass):
    for entry in hass.config_entries.async_entries(DOMAIN):
        if getattr(entry, "runtime_data", None):
            return entry
    return None


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/get"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get(hass, connection, msg):
    if not (entry := _entry(hass)):
        connection.send_error(msg["id"], "nicht_bereit", "Integration lädt noch")
        return
    r = entry.runtime_data
    connection.send_result(msg["id"], {
        "data": {**r.data, "zonen": r.zonen}, "letzte": r.letzte, "aus": list(r.aus), "gesperrt": r.gesendet, "protokoll": r.protokoll,
        "dienste": sorted(d for d in hass.services.async_services_for_domain("notify")
                          if d.startswith("mobile_app_"))})


ZONE = vol.Schema({vol.Required("id"): str, vol.Required("zone"): str,
                   vol.Required("nachricht"): str}, extra=vol.ALLOW_EXTRA)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/save",
                                  vol.Required("data"): dict})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass, connection, msg):
    if not (entry := _entry(hass)):
        connection.send_error(msg["id"], "nicht_bereit", "Integration lädt noch")
        return
    daten = {k: v for k, v in msg["data"].items() if k in KEYS}
    try:
        daten["zonen"] = [ZONE(z) for z in daten["zonen"]]
        assert daten["person"] and daten["eigene_nummer"] and daten["empfaenger_nummer"]
    except (vol.Invalid, KeyError, AssertionError):
        connection.send_error(msg["id"], "ungueltig", "Bitte alle Pflichtfelder ausfüllen")
        return
    if daten.get("heim_wlan") and not (daten.get("heim_ssid_sensor") and daten.get("heim_ssid")):
        connection.send_error(msg["id"], "ungueltig", "Für WLAN bitte SSID-Sensor und WLAN-Name angeben")
        return
    hass.config_entries.async_update_entry(entry, data=daten, options={})
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/action",
                                  vol.Required("key"): str,
                                  vol.Required("action"): vol.In(["test", "an", "aus", "frei", "fehler"])})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_action(hass, connection, msg):
    if not (entry := _entry(hass)):
        connection.send_error(msg["id"], "nicht_bereit", "Integration lädt noch")
        return
    r = entry.runtime_data
    if msg["action"] == "test":
        zone = next((z for z in r.zonen if z["id"] == msg["key"]), None)
        ergebnis = await r.senden(zone, test=True) if zone else "Zone nicht gefunden"
        if ergebnis != "gesendet":
            connection.send_error(msg["id"], "fehler", ergebnis)
            return
    elif msg["action"] == "fehler":
        await r.fehler_loeschen()
    elif msg["action"] == "frei":
        await r.freigeben(msg["key"])
    else:
        # "an"/"aus" bezieht sich auf das Senden, "alle" ist der Urlaubsmodus
        await r.schalten(msg["key"], msg["action"] == "an")
    connection.send_result(msg["id"])
