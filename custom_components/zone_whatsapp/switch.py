from homeassistant.components.switch import SwitchEntity

from .const import zonen_name
from .entity import ZoneEntity


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    schalter = [Urlaubsmodus(runtime, "urlaub", "alle", "Urlaubsmodus")]
    schalter += [
        Schalter(runtime, f"{z['id']}_schalter", z["id"],
                 f"{zonen_name(hass, z)} aktiv")
        for z in runtime.zonen
    ]
    async_add_entities(schalter)


class Schalter(ZoneEntity, SwitchEntity):
    def __init__(self, runtime, key, schluessel, name):
        super().__init__(runtime, key, name)
        self.schluessel = schluessel

    @property
    def is_on(self):
        return self.schluessel not in self.runtime.aus

    async def async_turn_on(self, **kwargs):
        await self.runtime.schalten(self.schluessel, True)

    async def async_turn_off(self, **kwargs):
        await self.runtime.schalten(self.schluessel, False)


class Urlaubsmodus(Schalter):
    """Umgekehrt zu den Zonenschaltern: an = es wird nichts gesendet."""

    _attr_icon = "mdi:beach"

    @property
    def is_on(self):
        return self.schluessel in self.runtime.aus

    async def async_turn_on(self, **kwargs):
        await self.runtime.schalten(self.schluessel, False)

    async def async_turn_off(self, **kwargs):
        await self.runtime.schalten(self.schluessel, True)
