DOMAIN = "zone_whatsapp"


def schutz(data, art):
    """Ist der Zusatzschutz "wlan" oder "zeit" an? (3.9.0 speicherte nur heim_modus)"""
    return data.get(f"heim_{art}", data.get("heim_modus") == art)


def lese_zonen(data):
    """Liefert die Zonenliste, auch aus dem alten Format (zone_1 bis zone_4)."""
    if "zonen" in data:
        return [{"id": f"zone{i}", **z} for i, z in enumerate(data["zonen"])]
    return [
        {
            "id": f"zone{i - 1}",
            "name": "",
            "zone": data[f"zone_{i}"],
            "nachricht": data.get(f"nachricht_{i}", ""),
            "verzoegerung": data.get("verzoegerung_minuten", 0),
        }
        for i in range(1, 5)
        if data.get(f"zone_{i}")
    ]


def zonen_name(hass, zone):
    if zone.get("name"):
        return zone["name"]
    state = hass.states.get(zone["zone"])
    return state.name if state else zone["zone"]
