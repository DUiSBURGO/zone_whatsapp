DOMAIN = "zone_whatsapp"


def lese_zonen(data):
    """Liefert die Zonenliste, auch aus dem alten Format (zone_1 bis zone_4)."""
    if "zonen" in data:
        return [dict(z) for z in data["zonen"]]
    return [
        {
            "name": "",
            "zone": data[f"zone_{i}"],
            "nachricht": data.get(f"nachricht_{i}", ""),
            "verzoegerung": data.get("verzoegerung_minuten", 0),
        }
        for i in range(1, 5)
        if data.get(f"zone_{i}")
    ]
