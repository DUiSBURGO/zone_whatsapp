from homeassistant.components import frontend
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from .panel import async_setup_panel
from .const import schutz
from .runtime import Runtime

PLATFORMS = ["switch", "sensor", "button"]


async def async_setup_entry(hass, entry):
    runtime = Runtime(hass, entry)
    await runtime.laden()
    entry.runtime_data = runtime
    person = hass.states.get(runtime.data["person"])
    runtime.log(f"Integration gestartet, Person: {person.state if person else 'noch unbekannt'}")

    # Schalter, Sensoren und Buttons gelöschter Zonen entfernen
    gueltig = {f"{entry.entry_id}_urlaub"} | {
        f"{entry.entry_id}_{z['id']}_{art}"
        for z in runtime.zonen for art in ("schalter", "letzte", "test", "status")
    }
    registry = er.async_get(hass)
    for eintrag in er.async_entries_for_config_entry(registry, entry.entry_id):
        if eintrag.unique_id not in gueltig:
            registry.async_remove(eintrag.entity_id)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await async_setup_panel(hass, entry)
    entry.async_on_unload(async_track_state_change_event(
        hass, [runtime.data["person"]], runtime.person_geaendert))
    # GPS kann nach der Person eintreffen, deshalb die Tracker mit beobachten
    beobachten = list(person.attributes.get("device_trackers", [])) if person else []
    if ssid := runtime.data.get("heim_ssid_sensor"):
        beobachten.append(ssid)
    if beobachten:
        entry.async_on_unload(async_track_state_change_event(
            hass, beobachten, runtime.heimkehr_pruefen))
    entry.async_on_unload(lambda: runtime.heim_timer and runtime.heim_timer())
    if schutz(runtime.data, "zeit"):
        runtime.heimkehr_pruefen()
    if sensor := runtime.data.get("gateway_sensor"):
        entry.async_on_unload(async_track_state_change_event(
            hass, [sensor], runtime.gateway_pruefen))
        entry.async_on_unload(lambda: runtime.warnung and runtime.warnung())
        runtime.gateway_pruefen()
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_reload_entry(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass, entry):
    if "zone-whatsapp" in hass.data.get("frontend_panels", {}):
        frontend.async_remove_panel(hass, "zone-whatsapp")
