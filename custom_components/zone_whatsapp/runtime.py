import asyncio
import logging
import uuid
from datetime import timedelta

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, lese_zonen, zonen_name

_LOGGER = logging.getLogger(__name__)


class Runtime:
    def __init__(self, hass, entry):
        self.hass = hass
        self.entry = entry
        self.data = {**entry.data, **entry.options}
        self.zonen = lese_zonen(self.data)
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.letzte = {}
        self.aus = set()  # abgeschaltete Schalter
        self.gesendet = {}  # Zone -> Zeitpunkt, gesperrt bis zur Heimkehr
        self.tasks = {}
        self.protokoll = []

    async def laden(self):
        gespeichert = await self.store.async_load() or {}
        self.letzte = gespeichert.get("letzte", {})
        self.aus = set(gespeichert.get("aus", []))
        self.gesendet = gespeichert.get("gesperrt", {})
        self.protokoll = gespeichert.get("protokoll", [])

    def inhalt(self):
        return {"letzte": self.letzte, "aus": list(self.aus),
                "gesperrt": self.gesendet, "protokoll": self.protokoll}

    async def speichern(self):
        await self.store.async_save(self.inhalt())
        async_dispatcher_send(self.hass, self.signal)

    async def freigeben(self, zone_id):
        self.gesendet.pop(zone_id, None)
        await self.speichern()

    async def fehler_loeschen(self):
        self.letzte = {k: v for k, v in self.letzte.items() if v["ergebnis"] == "gesendet"}
        await self.speichern()

    def status(self, zone_id):
        if "alle" in self.aus:
            return "Urlaubsmodus"
        if zone_id in self.aus:
            return "Ausgeschaltet"
        return "Gesperrt" if zone_id in self.gesendet else "Bereit"

    async def schalten(self, key, an):
        if an:
            self.aus.discard(key)
        else:
            self.aus.add(key)
            for zone_id, task in self.tasks.items():
                if key in (zone_id, "alle"):
                    task.cancel()
        await self.speichern()

    def state_name(self, zone_entity):
        if zone_entity == "zone.home":
            return "home"
        zone = self.hass.states.get(zone_entity)
        return zone.attributes.get("friendly_name") if zone else None

    def im_zeitfenster(self, z):
        jetzt = dt_util.now()
        if z.get("tage") and str(jetzt.weekday()) not in z["tage"]:
            return False
        uhr = jetzt.strftime("%H:%M:%S")
        von, bis = z.get("von") or "00:00:00", z.get("bis") or "23:59:59"
        if von <= bis:
            return von <= uhr <= bis
        return uhr >= von or uhr <= bis  # Fenster über Mitternacht

    def text(self, z):
        jetzt = dt_util.now()
        fahrzeit = ankunft = "?"
        sensor = self.hass.states.get(self.data.get("fahrzeit_sensor") or "")
        if sensor:
            try:
                minuten = float(sensor.state)
                einheit = sensor.attributes.get("unit_of_measurement")
                minuten *= {"s": 1 / 60, "h": 60}.get(einheit, 1)
                fahrzeit = f"{round(minuten)} Minuten"
                ankunft = f"{jetzt + timedelta(minutes=minuten):%H:%M}"
            except ValueError:
                pass
        person = self.hass.states.get(self.data["person"])
        werte = {
            "zone": zonen_name(self.hass, z),
            "uhrzeit": f"{jetzt:%H:%M}",
            "fahrzeit": fahrzeit,
            "ankunft": ankunft,
            "name": person.name if person else "",
        }
        nachricht = z["nachricht"]
        for key, wert in werte.items():
            nachricht = nachricht.replace("{" + key + "}", wert)
        return nachricht

    async def senden(self, z, test=False):
        nachricht = self.text(z)
        ziele = z.get("empfaenger") or [self.data["empfaenger_nummer"]]
        if test:  # Tests gehen nur an die eigene Nummer
            nachricht = f"[Test] {nachricht}"
            ziele = [self.data["eigene_nummer"]]
        ergebnis = "gesendet"
        for ziel in ziele:
            try:
                await self.hass.services.async_call(
                    "whatsapp", "send_message",
                    {"target": ziel, "message": nachricht},  # ohne "account": Standardkonto
                    blocking=True,
                )
            except Exception as err:  # Fehler im Sensor anzeigen
                _LOGGER.error("Senden an %s fehlgeschlagen: %s", ziel, err)
                ergebnis = f"Fehler: {err}"
        if test:  # zählt nicht als "zuletzt gesendet"
            return ergebnis
        self.letzte[z["id"]] = {
            "zeit": dt_util.utcnow().isoformat(),
            "ergebnis": ergebnis,
            "nachricht": nachricht,
        }
        await self.speichern()
        await self.melden(z, ergebnis, nachricht)
        return ergebnis

    async def melden(self, z, ergebnis, nachricht):
        art = self.data.get("bestaetigung") or "aus"
        ok = ergebnis == "gesendet"
        inhalt = {
            "title": f"{'✅ WhatsApp gesendet' if ok else '⚠️ WhatsApp fehlgeschlagen'} ({zonen_name(self.hass, z)})",
            "message": nachricht if ok else ergebnis,
        }
        dienst = (self.data.get("rueckfrage_dienst") or "").removeprefix("notify.")
        ziele = []
        if art in ("ha", "beides"):
            ziele.append(("persistent_notification", "create", inhalt))
        if art in ("push", "beides") and dienst:
            ziele.append(("notify", dienst, inhalt))
        for domain, service, daten in ziele:
            try:
                await self.hass.services.async_call(domain, service, daten, blocking=True)
            except Exception as err:
                _LOGGER.warning("Mitteilung fehlgeschlagen: %s", err)

    async def rueckfrage(self, z):
        token = uuid.uuid4().hex
        ja, nein = f"ZW_JA_{token}", f"ZW_NEIN_{token}"
        antwort = self.hass.loop.create_future()

        @callback
        def reagiert(event):
            aktion = event.data.get("action")
            if aktion in (ja, nein) and not antwort.done():
                antwort.set_result(aktion == ja)

        abmelden = self.hass.bus.async_listen("mobile_app_notification_action", reagiert)
        try:
            await self.hass.services.async_call(
                "notify", self.data["rueckfrage_dienst"].removeprefix("notify."),
                {"title": f"WhatsApp senden? ({zonen_name(self.hass, z)})",
                 "message": self.text(z),
                 "data": {"tag": f"zw_{z['id']}", "actions": [
                     {"action": ja, "title": "Senden"},
                     {"action": nein, "title": "Abbrechen"}]}},
                blocking=True,
            )
            minuten = float(self.data.get("rueckfrage_timeout") or 5)
            return await asyncio.wait_for(antwort, minuten * 60)
        except TimeoutError:
            return False  # keine Antwort = nicht senden
        finally:
            abmelden()

    def log(self, text, z=None):
        if z:
            text = f"{zonen_name(self.hass, z)}: {text}"
        self.protokoll = [{"zeit": dt_util.utcnow().isoformat(), "text": text}, *self.protokoll][:80]
        self.store.async_delay_save(self.inhalt, 2)

    async def ausloesen(self, z):
        await asyncio.sleep(float(z.get("verzoegerung") or 0) * 60)
        if self.data.get("rueckfrage"):
            self.log("Rückfrage ans Handy gesendet", z)
            if not await self.rueckfrage(z):
                self.log("Nicht gesendet (abgebrochen oder keine Antwort)", z)
                return
        self.gesendet[z["id"]] = dt_util.utcnow().isoformat()
        self.log(f"Senden: {await self.senden(z)}", z)

    def hindernis(self, z):
        if "alle" in self.aus:
            return "Urlaubsmodus ist an"
        if z["id"] in self.aus:
            return "Zone ist ausgeschaltet"
        if z["id"] in self.gesendet:
            return "gesperrt bis zur Heimkehr"
        if not self.im_zeitfenster(z):
            return "außerhalb von Wochentag oder Zeitfenster"
        return None

    @callback
    def person_geaendert(self, event):
        old = event.data.get("old_state")
        new = event.data.get("new_state")
        if old is None or new is None or old.state == new.state:
            return
        self.log(f"Person: {old.state} → {new.state}")
        unklar = ("unknown", "unavailable")
        if old.state in unklar or new.state in unklar:
            self.log("Ignoriert, weil der Standort unbekannt war")
            return
        if new.state == self.state_name(self.data.get("zuhause_zone") or "zone.home"):
            if self.gesendet:
                self.gesendet.clear()
                self.log("Zuhause: alle Sperren aufgehoben")
                self.hass.async_create_task(self.speichern())
        for z in self.zonen:
            name = self.state_name(z["zone"])
            if name is None:
                self.log(f"Ort {z['zone']} nicht gefunden", z)
                continue
            verlassen = z.get("ereignis") == "verlassen"
            betreten, raus = new.state == name, old.state == name
            task = self.tasks.get(z["id"])
            wartet = task is not None and not task.done()
            if wartet and (betreten if verlassen else raus):
                task.cancel()
                self.log("Wartende Nachricht abgebrochen (umgekehrt)", z)
            if not (raus if verlassen else betreten):
                continue
            if grund := self.hindernis(z):
                self.log(f"Nicht gesendet: {grund}", z)
                continue
            if wartet:
                task.cancel()
            self.log(f"Ausgelöst, sendet in {z.get('verzoegerung') or 0} min", z)
            self.tasks[z["id"]] = self.entry.async_create_background_task(
                self.hass, self.ausloesen(z), f"{DOMAIN}_{z['id']}"
            )
