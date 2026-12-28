const L = [["+49","🇩🇪 Deutschland"],["+90","🇹🇷 Türkei"],["+48","🇵🇱 Polen"],["+39","🇮🇹 Italien"],["+43","🇦🇹 Österreich"],["+33","🇫🇷 Frankreich"],["+34","🇪🇸 Spanien"],["+44","🇬🇧 England"],["+31","🇳🇱 Niederlande"],["+41","🇨🇭 Schweiz"]];
const TABS = [["start","▦","Übersicht"],["zonen","📍","Zonen"],["person","👤","Person"],["meldung","🔔","Meldungen"]];
const e = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const CSS = `:host{display:block;min-height:100%;background:#0d131b;color:#e8edf2;font-family:system-ui,sans-serif;color-scheme:dark}
header{display:flex;gap:12px;align-items:center;padding:calc(12px + env(safe-area-inset-top)) 16px 12px;border-bottom:1px solid #263040}
main{max-width:640px;margin:auto;padding:16px 16px 120px}
.card{background:#151b24;border:1px solid #2a3442;border-radius:18px;padding:16px;margin-bottom:14px}
.row{display:flex;gap:10px;align-items:center;justify-content:space-between}
.stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;text-align:center}.stats b{display:block;font-size:26px;color:#4caf8e}
small{color:#8d99a8}label{display:block;margin:12px 0 4px;font-size:14px}
input,select,textarea{box-sizing:border-box;width:100%;padding:11px;border-radius:10px;border:1px solid #2a3442;background:#1d2430;color:inherit;font:inherit;font-size:16px}
input[type=checkbox]{width:22px;height:22px}
button{padding:11px 14px;border-radius:12px;border:1px solid #2a3442;background:#1d2430;color:inherit;font:inherit}
.main{background:#173532;color:#6fe0b8;width:100%;margin-top:14px}.del{background:#2e1824;width:100%;margin-top:8px}
nav{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(12px + env(safe-area-inset-bottom));display:flex;gap:4px;background:#1a222ef2;border:1px solid #2a3442;border-radius:30px;padding:6px}
nav button{border:0;background:none;border-radius:24px;font-size:12px;min-width:76px}nav .on{background:#263a47}
#msg{color:#ffcf66;min-height:1em}`;

class ZoneWhatsAppPanel extends HTMLElement {
  set hass(h) { const neu = !this._h; this._h = h; if (neu) { this.attachShadow({mode:"open"}); this.tab = "start"; this.load(); } }
  async ws(type, extra) { return this._h.callWS({type: "zone_whatsapp/" + type, ...extra}); }
  async load(msg = "") {
    try { this.s = await this.ws("get"); this.render(msg); }
    catch (err) { this.shadowRoot.textContent = "Lädt …"; setTimeout(() => this.load(msg), 2000); }
  }
  name(id) { return this._h.states[id]?.attributes.friendly_name || id || ""; }
  ents(domain) { return Object.keys(this._h.states).filter(i => i.startsWith(domain + ".")).map(i => [i, this.name(i)]); }
  sel(k, list, v, leer) { return `<select data-k="${k}">${leer ? `<option value="">–</option>` : ""}${list.map(([a,b]) => `<option value="${e(a)}" ${a === v ? "selected" : ""}>${e(b)}</option>`).join("")}</select>`; }
  inp(k, v, type = "text") { return `<input data-k="${k}" type="${type}" value="${e(v)}">`; }
  tel(k, voll = "") {
    const land = L.find(l => voll.startsWith(l[0]))?.[0] || "+49";
    return this.sel(k + "_land", L.map(([a,b]) => [a, `${b} (${a})`]), land) + this.inp(k, voll.startsWith(land) ? voll.slice(land.length) : voll, "tel");
  }
  start() {
    const {data, letzte, aus, gesperrt} = this.s, l = Object.values(letzte), ok = l.filter(x => x.ergebnis === "gesendet").length;
    return `<div class="card"><div class="stats"><div><b>${data.zonen.length}</b>Zonen</div><div><b>${ok}</b>Zuletzt ok</div><div data-fehler><b>${l.length - ok}</b>Fehler ›</div></div></div>
    ${this.zeigeFehler ? this.fehler() : ""}
    <div class="card row"><div>🏖️ <b>Urlaubsmodus</b><br><small>An = es wird nichts automatisch gesendet.</small></div><input type="checkbox" data-sw="alle" ${aus.includes("alle") ? "checked" : ""}></div>
    ${data.zonen.map(z => { const x = letzte[z.id]; return `<div class="card"><div class="row"><div><b>${e(z.name || this.name(z.zone))}</b><br><small>${z.ereignis === "verlassen" ? "Beim Verlassen" : "Bei Ankunft"} · ${+z.verzoegerung || 0} min</small></div><input type="checkbox" data-sw="${e(z.id)}" ${aus.includes(z.id) ? "" : "checked"}></div>
      <p><small>${x ? `${x.ergebnis === "gesendet" ? "✅" : "⚠️"} ${new Date(x.zeit).toLocaleString("de-DE")}` : "Noch nichts gesendet"}</small></p><p>${this.status(z.id, aus, gesperrt)}</p><button data-test="${e(z.id)}">Test senden</button> ${gesperrt[z.id] ? `<button data-frei="${e(z.id)}">Wieder freigeben</button>` : ""}</div>`; }).join("")}${this.protokoll()}`;
  }
  protokoll() {
    const zeile = p => `<p><small>${new Date(p.zeit).toLocaleString("de-DE")}</small><br>${e(p.text)}</p>`;
    const alle = this.s.protokoll || [], rest = alle.slice(5);
    return `<div class="card"><div class="row"><b>📋 Protokoll</b><button data-neu>Aktualisieren</button></div>${alle.slice(0, 5).map(zeile).join("") || "<p><small>Noch keine Einträge</small></p>"}${rest.length ? `<details><summary>Weitere Einträge anzeigen (${rest.length})</summary>${rest.map(zeile).join("")}</details>` : ""}</div>`;
  }
  fehler() {
    const {data, letzte} = this.s;
    const liste = Object.entries(letzte).filter(([, x]) => x.ergebnis !== "gesendet");
    if (!liste.length) return `<div class="card">✅ Keine Fehler</div>`;
    return `<div class="card">${liste.map(([id, x]) => { const z = data.zonen.find(z => z.id === id); return `<p><b>${e(z ? z.name || this.name(z.zone) : "Gelöschte Zone")}</b><br><small>${new Date(x.zeit).toLocaleString("de-DE")}</small><br>${e(x.ergebnis)}</p>`; }).join("")}<button class="del" data-reset>Fehler zurücksetzen</button></div>`;
  }
  status(id, aus, gesperrt) {
    if (aus.includes("alle")) return "🏖️ Pausiert (Urlaubsmodus)";
    if (aus.includes(id)) return "⚪ Ausgeschaltet";
    if (gesperrt[id]) return `🔒 Gesendet am ${new Date(gesperrt[id]).toLocaleString("de-DE", {dateStyle:"short", timeStyle:"short"})}, wieder bereit nach Heimkehr`;
    return "🟢 Bereit";
  }
  zonen() {
    const zs = this.s.data.zonen;
    if (this.edit == null) return zs.map((z,i) => `<div class="card row" data-edit="${i}"><b>📍 ${e(z.name || this.name(z.zone))}</b><span>›</span></div>`).join("") + `<button class="main" data-edit="-1">➕ Zone hinzufügen</button>`;
    const z = zs[this.edit] || {};
    return `<div class="card"><label>Name</label>${this.inp("name", z.name)}<label>Ort</label>${this.sel("zone", this.ents("zone"), z.zone, true)}
    <label>Wann senden?</label>${this.sel("ereignis", [["ankunft","Bei Ankunft"],["verlassen","Beim Verlassen"]], z.ereignis)}
    <label>Nachricht</label><textarea data-k="nachricht" rows="3">${e(z.nachricht)}</textarea><small>{zone} {uhrzeit} {fahrzeit} {ankunft} {name}</small>
    <label>Verzögerung (Minuten)</label>${this.inp("verzoegerung", z.verzoegerung || 0, "number")}
    <label>Mindestabstand in Metern (nur beim Verlassen, 0 = aus)</label>${this.inp("abstand", z.abstand || 0, "number")}
    <label>Wochentage (keiner = jeden Tag)</label><div class="row">${["Mo","Di","Mi","Do","Fr","Sa","So"].map((t,i) => `<span>${t}<br><input type="checkbox" data-tag="${i}" ${z.tage?.includes(String(i)) ? "checked" : ""}></span>`).join("")}</div>
    <label>Von</label>${this.inp("von", z.von, "time")}<label>Bis</label>${this.inp("bis", z.bis, "time")}
    <label>Andere Empfänger (mit Vorwahl, Komma-getrennt)</label>${this.inp("empfaenger", (z.empfaenger || []).join(", "))}
    <button class="main" data-save>Speichern</button>${this.edit >= 0 ? `<button class="del" data-del>Zone löschen</button>` : ""}<button class="del" data-back>Abbrechen</button></div>`;
  }
  person() {
    const d = this.s.data;
    return `<div class="card"><label>Person</label>${this.sel("person", this.ents("person"), d.person)}<label>Deine Nummer</label>${this.tel("eigene_nummer", d.eigene_nummer)}<label>Empfänger</label>${this.tel("empfaenger_nummer", d.empfaenger_nummer)}<label>Person des Empfängers (optional)</label>${this.sel("empfaenger_person", this.ents("person"), d.empfaenger_person, true)}<small>Ist sie bei dir, bekommt ihre Nummer keine Nachricht.</small><label>Zuhause-Zone</label>${this.sel("zuhause_zone", this.ents("zone"), d.zuhause_zone || "zone.home")}<button class="main" data-save>Speichern</button></div>`;
  }
  meldung() {
    const d = this.s.data;
    return `<div class="card"><label>Vor dem Senden nachfragen</label><input type="checkbox" data-k="rueckfrage" ${d.rueckfrage ? "checked" : ""}><label>Dein Handy</label>${this.sel("rueckfrage_dienst", this.s.dienste.map(x => [x,x]), d.rueckfrage_dienst, true)}<label>Wartezeit (Minuten)</label>${this.inp("rueckfrage_timeout", d.rueckfrage_timeout || 5, "number")}<label>Fahrzeit-Sensor</label>${this.sel("fahrzeit_sensor", this.ents("sensor").filter(([i]) => this._h.states[i].attributes.device_class === "duration"), d.fahrzeit_sensor, true)}
    <label>Gateway-Status (warnt bei Trennung)</label>${this.sel("gateway_sensor", [...this.ents("binary_sensor"), ...this.ents("sensor")].filter(([i]) => /whatsapp/i.test(i)), d.gateway_sensor, true)}<label>Zusätzlicher Schutz für „Zuhause“ (GPS gilt immer)</label>${[["wlan","Muss im Heim-WLAN sein"],["zeit","Muss eine Mindestzeit zuhause sein"]].map(([a,t]) => `<div class="row"><span>${t}</span><input type="checkbox" data-k="heim_${a}" ${d["heim_"+a] ?? d.heim_modus === a ? "checked" : ""}></div>`).join("")}<label>SSID-Sensor deines Handys (nur WLAN)</label>${this.sel("heim_ssid_sensor", this.ents("sensor").filter(([i]) => /ssid/i.test(i)), d.heim_ssid_sensor, true)}<label>Name deines WLANs (nur WLAN)</label>${this.inp("heim_ssid", d.heim_ssid)}<label>Mindestzeit in Minuten (nur Mindestzeit)</label>${this.inp("heim_minuten", d.heim_minuten || 20, "number")}<label>Mitteilung nach dem Senden</label>${this.sel("bestaetigung", [["aus","Keine"],["ha","In Home Assistant"],["push","Push aufs Handy"],["beides","Beides"]], d.bestaetigung || "aus")}<small>Für Push oben „Dein Handy“ auswählen.</small><label>In der Seitenleiste anzeigen</label><input type="checkbox" data-k="seitenleiste" ${d.seitenleiste === false ? "" : "checked"}><br><small>Wieder einblenden: Integration → Zahnrad → Benachrichtigung.</small><button class="main" data-save>Speichern</button></div>`;
  }
  render(msg = "") {
    const r = this.shadowRoot;
    r.innerHTML = `<style>${CSS}</style><header><button id="menu">☰</button><div><b>Zone WhatsApp</b><br><small>Home Assistant</small></div></header><main><p id="msg">${e(msg)}</p>${this[this.tab]()}</main><nav>${TABS.map(([k,i,t]) => `<button data-tab="${k}" class="${k === this.tab ? "on" : ""}">${i}<br>${t}</button>`).join("")}</nav>`;
    const on = (q, ev, fn) => r.querySelectorAll(q).forEach(el => el.addEventListener(ev, () => fn(el)));
    on("#menu", "click", () => this.dispatchEvent(new Event("hass-toggle-menu", {bubbles:true, composed:true})));
    on("[data-tab]", "click", el => { this.tab = el.dataset.tab; this.edit = null; this.tab === "start" ? this.load() : this.render(); });
    on("[data-edit]", "click", el => { this.edit = +el.dataset.edit; this.render(); });
    on("[data-back]", "click", () => { this.edit = null; this.render(); });
    on("[data-del]", "click", el => { if (!el.dataset.sicher) { el.dataset.sicher = 1; el.textContent = "Wirklich löschen?"; return; } const zs = [...this.s.data.zonen]; zs.splice(this.edit, 1); this.save({...this.s.data, zonen: zs}); });
    on("[data-save]", "click", () => this.collect());
    on("[data-sw]", "change", el => { const urlaub = el.dataset.sw === "alle"; this.action(el.dataset.sw, el.checked !== urlaub ? "an" : "aus"); });
    on("[data-fehler]", "click", () => { this.zeigeFehler = !this.zeigeFehler; this.render(); });
    on("[data-reset]", "click", () => { this.zeigeFehler = false; this.action("alle", "fehler", "Fehler zurückgesetzt ✅"); });
    on("[data-neu]", "click", () => this.load());
    on("[data-frei]", "click", el => this.action(el.dataset.frei, "frei", "Zone wieder freigegeben ✅"));
    on("[data-test]", "click", el => { el.disabled = true; this.action(el.dataset.test, "test", "Test an deine Nummer gesendet ✅"); });
  }
  collect() {
    const v = {};
    this.shadowRoot.querySelectorAll("[data-k]").forEach(el => v[el.dataset.k] = el.type === "checkbox" ? el.checked : el.type === "number" ? +el.value : el.value);
    const data = {...this.s.data};
    if (this.tab === "zonen") {
      if (!v.zone || !v.nachricht.trim()) { this.shadowRoot.getElementById("msg").textContent = "Ort und Nachricht fehlen."; scrollTo(0,0); return; }
      v.tage = [...this.shadowRoot.querySelectorAll("[data-tag]:checked")].map(el => el.dataset.tag);
      v.empfaenger = v.empfaenger.split(",").map(n => n.replace(/[^\d+]/g, "").replace(/^00/, "+").replace(/^0/, "+49")).filter(Boolean);
      for (const k of ["von","bis"]) if (v[k] && v[k].length === 5) v[k] += ":00";
      const zs = [...data.zonen], alt = zs[this.edit];
      v.id = alt?.id || Date.now().toString(36);
      if (alt) zs[this.edit] = v; else zs.push(v);
      data.zonen = zs;
    } else {
      if (this.tab === "person") for (const k of ["eigene_nummer","empfaenger_nummer"]) {
        let n = v[k].replace(/[^\d+]/g, "").replace(/^00/, "+");
        if (n && !n.startsWith("+")) n = v[k+"_land"] + (v[k+"_land"] === "+39" ? n : n.replace(/^0+/, ""));
        v[k] = n;
      }
      Object.assign(data, v);
    }
    this.save(data);
  }
  async save(data) {
    try { await this.ws("save", {data}); this.edit = null; setTimeout(() => this.load("Gespeichert ✅"), 1500); }
    catch (err) { this.shadowRoot.getElementById("msg").textContent = err.message; scrollTo(0,0); }
  }
  async action(key, action, ok = "") {
    try { await this.ws("action", {key, action}); this.load(ok); }
    catch (err) { this.load("⚠️ " + err.message); }
  }
}
customElements.define("zone-whatsapp-panel", ZoneWhatsAppPanel);
