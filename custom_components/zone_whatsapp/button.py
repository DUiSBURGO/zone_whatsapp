from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .const import zonen_name
from .entity import ZoneEntity


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    async_add_entities(
        TestButton(runtime, z, zonen_name(hass, z)) for z in runtime.zonen)


class TestButton(ZoneEntity, ButtonEntity):
    def __init__(self, runtime, zone, name):
        super().__init__(runtime, f"{zone['id']}_test", f"{name} testen")
        self.zone = zone

    async def async_press(self):
        ergebnis = await self.runtime.senden(self.zone, test=True)
        if ergebnis != "gesendet":
            raise HomeAssistantError(ergebnis)
