from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.util import dt as dt_util

from .const import zonen_name
from .entity import ZoneEntity


async def async_setup_entry(hass, entry, async_add_entities):
    runtime = entry.runtime_data
    async_add_entities(
        cls(runtime, z, zonen_name(hass, z))
        for z in runtime.zonen for cls in (LetzteNachricht, ZonenStatus))


class LetzteNachricht(ZoneEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, runtime, zone, name):
        super().__init__(runtime, f"{zone['id']}_letzte", f"{name} zuletzt gesendet")
        self.zone_id = zone["id"]

    @property
    def native_value(self):
        letzte = self.runtime.letzte.get(self.zone_id)
        return dt_util.parse_datetime(letzte["zeit"]) if letzte else None

    @property
    def extra_state_attributes(self):
        letzte = self.runtime.letzte.get(self.zone_id) or {}
        return {k: letzte[k] for k in ("ergebnis", "nachricht") if k in letzte}


class ZonenStatus(ZoneEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ["Bereit", "Gesperrt", "Ausgeschaltet", "Urlaubsmodus"]
    _attr_icon = "mdi:traffic-light"

    def __init__(self, runtime, zone, name):
        super().__init__(runtime, f"{zone['id']}_status", f"{name} Status")
        self.zone_id = zone["id"]

    @property
    def native_value(self):
        return self.runtime.status(self.zone_id)
