import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, Event, callback
from homeassistant.helpers.event import async_track_state_change_event

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = {**entry.data, **entry.options}
    state = {"sent": False, "task": None}
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = state

    def zone_state_name(zone_entity):
        if not zone_entity:
            return None
        if zone_entity == "zone.home":
            return "home"
        zone = hass.states.get(zone_entity)
        if zone is None:
            return None
        return zone.attributes.get("friendly_name")

    async def send_after_delay(zone_entity, message):
        delay_min = data.get("verzoegerung_minuten") or 0
        try:
            delay_min = float(delay_min)
        except (TypeError, ValueError):
            delay_min = 0
        if delay_min > 0:
            await asyncio.sleep(delay_min * 60)
        person = hass.states.get(data["person"])
        if person is None or person.state != zone_state_name(zone_entity):
            return
        if state["sent"]:
            return
        state["sent"] = True
        await hass.services.async_call(
            "whatsapp",
            "send_message",
            {
                "account": data["eigene_nummer"],
                "target": data["empfaenger_nummer"],
                "message": message,
            },
            blocking=False,
        )

    @callback
    def person_changed(event: Event):
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        if old is None or new is None or old.state == new.state:
            return
        if new.state in ("unknown", "unavailable"):
            return
        # Reset zuhause
        if new.state == zone_state_name(data.get("zuhause_zone") or "zone.home"):
            state["sent"] = False
            return
        if state["sent"]:
            return
        for i in range(1, 5):
            zone_entity = data.get(f"zone_{i}")
            message = data.get(f"nachricht_{i}")
            if not zone_entity or not message:
                continue
            if zone_entity == "zone.home":
                continue
            if new.state == zone_state_name(zone_entity):
                if state["task"] and not state["task"].done():
                    state["task"].cancel()
                state["task"] = hass.async_create_task(
                    send_after_delay(zone_entity, message)
                )
                break

    entry.async_on_unload(
        async_track_state_change_event(hass, [data["person"]], person_changed)
    )
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    state = hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    if state and state.get("task") and not state["task"].done():
        state["task"].cancel()
    return True
