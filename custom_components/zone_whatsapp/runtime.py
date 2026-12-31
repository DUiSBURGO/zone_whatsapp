import asyncio
import logging
import uuid
from datetime import timedelta

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.location import distance

from .const import DOMAIN, lese_zonen, schutz, zonen_name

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
        self.warnung = None
        self.heim_timer = None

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

    def ist_bei_mir(self, z):
        """Ist die Person des Standard-Empfängers in der Zone oder höchstens 300 m entfernt?"""
        andere = self.hass.states.get(self.data.get("empfaenger_person") or "")
        ich = self.hass.states.get(self.data["person"])
        if not andere or not ich:
            return False
        if andere.state == self.state_name(z["zone"]):
            return True
        a, b = ich.attributes, andere.attributes
        if "latitude" not in a or "latitude" not in b:
            return False
        meter = distance(a["latitude"], a["longitude"], b["latitude"], b["longitude"])
        return meter is not None and meter <= 300

    def ziele(self, z):
        standard = self.data["empfaenger_nummer"]
        ziele = z.get("empfaenger") or [standard]
        if self.ist_bei_mir(z):
            return [n for n in ziele if n != standard]
        return ziele

    async def senden(self, z, test=False):
        nachricht = self.text(z)
        ziele = [] if test else self.ziele(z)
        if test:  # Tests gehen nur an die eigene Nummer
            nachricht = f"[Test] {nachricht}"
            ziele = [self.data["eigene_nummer"]]
        offen, fehler = list(ziele), ""
        for pause in [0] if test else [0, 60, 300]:
            if pause:
                self.log(f"Fehlgeschlagen, neuer Versuch in {pause // 60} min", z)
                await asyncio.sleep(pause)
            rest = []
            for ziel in offen:
                try:
                    await self.hass.services.async_call(
                        "whatsapp", "send_message",
                        {"target": ziel, "message": nachricht},  # ohne "account": Standardkonto
                        blocking=True,
                    )
                    if not test:  # erst ein Erfolg sperrt die Zone
                        self.gesendet[z["id"]] = dt_util.utcnow().isoformat()
                except Exception as err:  # Fehler im Sensor anzeigen
                    _LOGGER.error("Senden an %s fehlgeschlagen: %s", ziel, err)
                    rest.append(ziel)
                    fehler = str(err)
            offen = rest
            if not offen:
                break
        ergebnis = f"Fehler: {fehler}" if offen else "gesendet"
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

    def aktuell(self):
        """Protokoll ohne Einträge, die älter als 7 Tage sind."""
        grenze = dt_util.utcnow() - timedelta(days=7)
        self.protokoll = [p for p in self.protokoll
                          if dt_util.parse_datetime(p["zeit"]) >= grenze]
        return self.protokoll

    def log(self, text, z=None):
        if z:
            text = f"{zonen_name(self.hass, z)}: {text}"
        self.protokoll = [{"zeit": dt_util.utcnow().isoformat(), "text": text}, *self.aktuell()][:1000]
        self.store.async_delay_save(self.inhalt, 2)

    async def weit_genug(self, z):
        """Beim Verlassen bis zu 60 min warten, bis der Mindestabstand erreicht ist."""
        abstand = float(z.get("abstand") or 0)
        if z.get("ereignis") != "verlassen" or not abstand:
            return True
        for runde in range(120):
            ich = self.hass.states.get(self.data["person"])
            ort = self.hass.states.get(z["zone"])
            if not ich or not ort or "latitude" not in ich.attributes:
                return True
            meter = distance(ich.attributes["latitude"], ich.attributes["longitude"],
                             ort.attributes["latitude"], ort.attributes["longitude"])
            if meter is None or meter >= abstand:
                return True
            if not runde:
                self.log(f"Wartet, bis du {int(abstand)} m entfernt bist", z)
            await asyncio.sleep(30)
        return False

    def gateway_weg(self):
        state = self.hass.states.get(self.data.get("gateway_sensor") or "")
        return state is not None and state.state in ("off", "unavailable", "disconnected")

    @callback
    def gateway_pruefen(self, event=None):
        if not self.gateway_weg():
            if self.warnung:
                self.warnung()
                self.warnung = None
        elif not self.warnung:  # erst warnen, wenn es 5 Minuten anhält
            self.warnung = async_call_later(self.hass, 300, self.gateway_warnen)

    async def gateway_warnen(self, jetzt):
        if not self.gateway_weg():
            return
        text = "Das WhatsApp Gateway ist seit 5 Minuten getrennt."
        self.log(text)
        inhalt = {"title": "⚠️ Zone WhatsApp", "message": text}
        await self.hass.services.async_call("persistent_notification", "create", inhalt)
        dienst = (self.data.get("rueckfrage_dienst") or "").removeprefix("notify.")
        if dienst:
            await self.hass.services.async_call("notify", dienst, inhalt)

    def nicht_daheim(self):
        """None, wenn die Heimkehr bestätigt ist, sonst der Grund dagegen."""
        person = self.hass.states.get(self.data["person"])
        heim = self.state_name(self.data.get("zuhause_zone") or "zone.home")
        if not person or person.state != heim:
            return "Person ist nicht zuhause"
        trackers = person.attributes.get("device_trackers", [])
        bestaetigt = False
        for tracker in trackers:
            state = self.hass.states.get(tracker)
            if state is None or state.state in ("unknown", "unavailable"):
                continue  # z. B. Uhr ohne Verbindung: nicht darauf warten
            if state.attributes.get("source_type") == "gps":
                if state.state != heim:
                    return f"{tracker} meldet {state.state}"
                bestaetigt = True
        if trackers and not bestaetigt:
            return "noch kein GPS-Gerät meldet zuhause"
        if schutz(self.data, "wlan"):
            sensor = self.hass.states.get(self.data.get("heim_ssid_sensor") or "")
            namen = [n.strip() for n in (self.data.get("heim_ssid") or "").split(",")]
            if not sensor or sensor.state not in namen:
                return "nicht im Heim-WLAN"
        if schutz(self.data, "zeit") and self.restzeit(person) > 0:
            return f"noch keine {int(self.data.get('heim_minuten') or 20)} min zuhause"
        return None

    def restzeit(self, person):
        dauer = float(self.data.get("heim_minuten") or 20) * 60
        return dauer - (dt_util.utcnow() - person.last_changed).total_seconds()

    @callback
    def heimkehr_pruefen(self, event=None):
        if not self.gesendet:
            return
        grund = self.nicht_daheim()
        if grund:
            person = self.hass.states.get(self.data["person"])
            heim = self.state_name(self.data.get("zuhause_zone") or "zone.home")
            if schutz(self.data, "zeit") and person and person.state == heim:
                if self.heim_timer:
                    self.heim_timer()
                self.heim_timer = async_call_later(
                    self.hass, max(self.restzeit(person), 0) + 1, self.heimkehr_pruefen)
        else:
            self.gesendet.clear()
            self.log("Zuhause bestätigt: alle Sperren aufgehoben")
            self.hass.async_create_task(self.speichern())

    async def ausloesen(self, z):
        await asyncio.sleep(float(z.get("verzoegerung") or 0) * 60)
        if not self.ziele(z):
            self.log("Nicht gesendet: Empfänger ist bei dir", z)
            return
        if self.data.get("rueckfrage"):
            self.log("Rückfrage ans Handy gesendet", z)
            if not await self.rueckfrage(z):
                self.log("Nicht gesendet (abgebrochen oder keine Antwort)", z)
                return
        if not await self.weit_genug(z):
            self.log("Nicht gesendet: Mindestabstand nicht erreicht", z)
            return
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
        heim = self.state_name(self.data.get("zuhause_zone") or "zone.home")
        unbestaetigt = None
        if new.state == heim:
            unbestaetigt = self.nicht_daheim()
            if unbestaetigt:
                self.log(f"Zuhause noch nicht bestätigt: {unbestaetigt}")
            self.heimkehr_pruefen()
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
            if verlassen and unbestaetigt and new.state == heim:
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
