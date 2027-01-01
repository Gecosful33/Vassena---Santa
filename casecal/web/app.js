/* DOM layer: lock screen, calendar, stays and owner area.
 * Labels come from the managers' portals and are therefore untrusted: every
 * string is inserted with textContent, never parsed as markup. Positions are
 * set through the CSSOM because the page's CSP forbids inline style attributes. */
(function () {
  "use strict";

  var C = CaseCalCrypto, L = CaseCalLogic, Store = CaseCalStore;
  var SVG_NS = "http://www.w3.org/2000/svg";
  var STORE = "casecal.keys.v1";
  var GUESTS_SHOWN = 4;
  var IT = "it-IT";

  var root = document.getElementById("app");
  var envelope = JSON.parse(document.getElementById("casecal-data").textContent);
  var genericTitle = document.title;
  var state = null;

  function blankState() {
    return {
      // `family` is the calendar, `owner` the figures: both open with the one password.
      // `house` is the house on show: the page deals with one at a time.
      // `extra` is the view on show instead of a house (P&L, rules or videos).
      family: null, owner: null, props: [], today: 0, house: null, year: null, extra: null, pnlYear: null,
      videoGroups: [], nextPanelCheck: 0,
      showPast: false, allGuests: {}, remembered: false,
      // The family's own entries: the current map, where changes are written (null =
      // read-only page), how far the log has been read, and the key that opens it.
      entries: {}, periods: {}, store: null, cursor: 0, familyKey: null,
      sync: { phase: "off", code: null },
      groups: [], // the families the entry form offers as fixed choices (empty: free text)
      palette: null
    };
  }

  /* ---------- small DOM helpers ---------- */

  function append(node, child) {
    if (child === null || child === undefined || child === false) return;
    if (Array.isArray(child)) { child.forEach(function (c) { append(node, c); }); return; }
    node.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  }

  function el(tag, attrs) {
    var node = document.createElement(tag);
    for (var name in attrs || {}) {
      var value = attrs[name];
      if (value === null || value === undefined || value === false) continue;
      if (name === "class") node.className = value;
      else if (name === "text") node.textContent = value;
      else if (name === "checked") node.checked = true;
      else if (name.slice(0, 2) === "on") node.addEventListener(name.slice(2), value);
      else node.setAttribute(name, value === true ? "" : value);
    }
    for (var i = 2; i < arguments.length; i++) append(node, arguments[i]);
    return node;
  }

  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }

  var ICONS = {
    play: "M5 3l8 5-8 5z",
    external: "M4 12l8-8M5 4h7v7",
    free: "M3 8.5l3.2 3.2L13 5",
    booking: "M4.5 7.5h7V13h-7zM6 7.5V5.6a2 2 0 0 1 4 0v1.9",
    lock: "M4.5 7.5h7V13h-7zM6 7.5V5.6a2 2 0 0 1 4 0v1.9",
    closed: "M8 2.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11zM5.2 8h5.6",
    unknown: "M6 6.2a2 2 0 1 1 3.1 1.7c-.7.5-1.1.9-1.1 1.8M8 12.3v.2",
    warning: "M8 2.5l6 10.5H2zM8 6.6v2.9M8 11.4v.2",
    critical: "M8 2.5l6 10.5H2zM8 6.6v2.9M8 11.4v.2",
    info: "M8 2.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11zM8 7.4v3.4M8 5.2v.2",
    refresh: "M13 8a5 5 0 1 1-1.5-3.6M13 2.8v2.6h-2.6"
  };

  function icon(name) {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("class", "ico ico-" + name);
    svg.setAttribute("aria-hidden", "true");
    var path = document.createElementNS(SVG_NS, "path");
    path.setAttribute("d", ICONS[name]);
    svg.appendChild(path);
    return svg;
  }

  /* ---------- formatting (Italian) ---------- */

  function dtf(options) { return new Intl.DateTimeFormat(IT, options); }
  var F = {
    day: dtf({ timeZone: "UTC", weekday: "short", day: "numeric", month: "short" }),
    dayYear: dtf({ timeZone: "UTC", weekday: "short", day: "numeric", month: "short", year: "numeric" }),
    short: dtf({ timeZone: "UTC", day: "numeric", month: "short" }),
    shortYear: dtf({ timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }),
    long: dtf({ timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year: "numeric" }),
    numeric: dtf({ timeZone: "UTC", day: "2-digit", month: "2-digit", year: "numeric" }),
    month: dtf({ timeZone: "UTC", month: "long", year: "numeric" }),
    monthName: dtf({ timeZone: "UTC", month: "long" }),
    monthShort: dtf({ timeZone: "UTC", month: "short" }),
    // Italian omits the thousands separator on four-digit numbers by default; in a
    // table of amounts "1.250,00" lines up and reads better than "1250,00".
    money: new Intl.NumberFormat(IT, { style: "currency", currency: "EUR", useGrouping: "always" }),
    money0: new Intl.NumberFormat(IT, { style: "currency", currency: "EUR", maximumFractionDigits: 0, useGrouping: "always" }),
    pct: new Intl.NumberFormat(IT, { style: "percent", maximumFractionDigits: 0 }),
    pct1: new Intl.NumberFormat(IT, { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 }),
    // For a column of amounts whose unit is said once, above the table.
    amount: new Intl.NumberFormat(IT, { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always" }),
    int: new Intl.NumberFormat(IT, { useGrouping: "always" })
  };
  var DOW = ["L", "M", "M", "G", "V", "S", "D"];

  function dateOf(day) { return new Date(day * L.DAY_MS); }
  function sameYear(day) { return L.parts(day).y === L.parts(state.today).y; }
  function dayLabel(day) { return (sameYear(day) ? F.day : F.dayYear).format(dateOf(day)); }
  /** The first day of a stay, beside its last: a year the last day will say is not said twice. */
  function startLabel(stay) {
    return L.parts(stay.start).y === L.parts(stay.end).y ? F.day.format(dateOf(stay.start)) : dayLabel(stay.start);
  }
  function shortLabel(day) { return (sameYear(day) ? F.short : F.shortYear).format(dateOf(day)); }
  function nights(n) { return n === 1 ? "1 notte" : F.int.format(n) + " notti"; }
  /** "gennaio" -> "Gennaio": Italian writes month names small, a table's first column does not. */
  function capital(text) { return text.charAt(0).toLocaleUpperCase(IT) + text.slice(1); }
  function euro(cents) { return cents === null || cents === undefined ? "–" : F.money.format(cents / 100); }
  function pct(ratio) { return ratio === null || ratio === undefined ? "–" : F.pct.format(ratio); }

  /** A timestamp in words. `genitive` gives "di ieri alle…" / "del 18 novembre…". */
  function stamp(ms, genitive) {
    var zone = state.family.tz;
    var when = new Date(ms);
    var time = dtf({ timeZone: zone, hour: "2-digit", minute: "2-digit" }).format(when);
    var day = L.todayInZone(zone, ms);
    if (day === state.today) return (genitive ? "di oggi alle " : "oggi alle ") + time;
    if (day === state.today - 1) return (genitive ? "di ieri alle " : "ieri alle ") + time;
    return (genitive ? "del " : "il ") +
      dtf({ timeZone: zone, day: "numeric", month: "long", year: "numeric" }).format(when) + " alle " + time;
  }

  /* ---------- remembered keys ---------- */

  function loadKeys() {
    try {
      var keys = JSON.parse(localStorage.getItem(STORE) || "null");
      return keys && typeof keys === "object" ? keys : null;
    } catch (err) { return null; }
  }
  function saveKeys(keys) { try { localStorage.setItem(STORE, JSON.stringify(keys)); } catch (err) { /* private mode */ } }
  function clearKeys() { try { localStorage.removeItem(STORE); } catch (err) { /* private mode */ } }

  /* ---------- lock screen ---------- */

  function passwordField(id, labelText, autocomplete) {
    var input = el("input", {
      class: "input", id: id, type: "password", required: true, autocomplete: autocomplete,
      autocapitalize: "none", autocorrect: "off", spellcheck: "false"
    });
    var toggle = el("button", { class: "btn", type: "button", "aria-pressed": "false", text: "Mostra" });
    toggle.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      toggle.textContent = show ? "Nascondi" : "Mostra";
      toggle.setAttribute("aria-pressed", String(show));
    });
    return {
      input: input,
      node: el("div", { class: "field" }, el("label", { for: id, text: labelText }),
        el("div", { class: "pw-row" }, input, toggle))
    };
  }

  function showError(node, message) {
    clear(node);
    if (!message) { node.hidden = true; return; }
    append(node, [icon("critical"), el("span", { text: message })]);
    node.hidden = false;
  }

  function renderLock(notice) {
    document.title = genericTitle;
    var field = passwordField("pw", "Password", "current-password");
    var remember = el("input", { type: "checkbox", checked: true });
    var error = el("p", { class: "error", role: "alert", hidden: true });
    var submit = el("button", { class: "btn primary", type: "submit", text: "Apri il calendario" });
    var form = el("form", { class: "lock-card", novalidate: true },
      el("h1", { text: genericTitle }),
      el("p", { text: notice || "Inserisci la password del calendario." }),
      field.node,
      el("label", { class: "check" }, remember, "Ricorda su questo dispositivo"),
      error, submit);

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (!field.input.value.trim()) { showError(error, "Scrivi la password."); return; }
      submit.disabled = true;
      submit.textContent = "Verifica in corso…";
      showError(error, "");
      C.deriveKey(field.input.value, envelope.kdf).then(function (key) {
        return C.unlock(envelope, key);
      }).then(function (opened) {
        if (!opened) throw new Error("Password non corretta.");
        if (remember.checked) {
          // Kept under the name it had when the figures had a password of their own:
          // a device that remembered the calendar's key then still opens the page now.
          saveKeys({ salt: envelope.kdf.salt, family: C.bytesToB64(opened.key) });
        } else {
          clearKeys();
        }
        enter(opened, remember.checked);
      }).catch(function (err) {
        submit.disabled = false;
        submit.textContent = "Apri il calendario";
        showError(error, err && err.message ? err.message : "Impossibile aprire il calendario.");
        field.input.select();
      });
    });

    clear(root);
    root.appendChild(el("main", { class: "lock" }, form));
    field.input.focus();
  }

  function lock() {
    stopWatching();
    clearKeys();
    hideTip();
    dropSheet();
    state = blankState();
    renderLock();
  }

  function enter(opened, remembered) {
    state = blankState();
    state.family = opened.family;
    state.owner = opened.owner;
    state.remembered = remembered;
    state.props = opened.family.properties.map(L.prepare);
    // The mark stands in for the photo a booking app would show on each bar.
    var marks = L.badges(state.props.map(function (prop) { return prop.label; }));
    // The photo itself, where the house has one, is on its tab and at the top of its view.
    var photos = L.photoUrls(opened.family.photos);
    state.props.forEach(function (prop, index) {
      prop.index = index;
      prop.badge = marks[index];
      prop.photo = photos[prop.id] || null;
    });
    state.videoGroups = L.videoGroups(state.props, opened.family.videos);
    state.today = L.todayInZone(opened.family.tz, Date.now());
    document.title = opened.family.title || genericTitle;
    // The house this device looked at last, or the first one.
    var last = lastHouse();
    state.house = state.props.some(function (prop) { return prop.id === last; }) ? last
      : (state.props.length ? state.props[0].id : null);

    // What the nightly build already knew, then whatever has been written since.
    state.familyKey = opened.key;
    state.entries = L.foldEvents((opened.family.entries || []).map(function (raw) {
      return Object.assign({ t: "set" }, raw);
    }), {});
    // Names come from a setting typed by hand: only plain, short, distinct ones are offered.
    (Array.isArray(opened.family.groups) ? opened.family.groups : []).forEach(function (name) {
      if (typeof name !== "string" || !name.trim() || name.length > 80) return;
      if (state.groups.indexOf(name.trim()) < 0) state.groups.push(name.trim());
    });
    state.palette = L.familyPalette(state.groups);
    var log = opened.family.log;
    state.store = Store.open(log, { storage: browserStorage() });
    state.cursor = log && typeof log.cursor === "number" ? log.cursor : 0;
    state.sync = { phase: state.store ? "loading" : "off", code: null };
    updating = { phase: "idle", code: null };
    watchUpdate();
    render();
    refreshEntries();
  }

  /* ---------- tooltip ---------- */

  var tip = null, tipAnchor = null, lastPointer = "mouse";

  /** Keep the readout next to its mark; drop it once the mark leaves the viewport. */
  function placeTip() {
    if (!tip || tip.hidden || !tipAnchor) return;
    var box = tipAnchor.getBoundingClientRect();
    var viewWidth = document.documentElement.clientWidth, viewHeight = window.innerHeight;
    if (box.bottom < 0 || box.top > viewHeight || box.right < 0 || box.left > viewWidth) { hideTip(); return; }
    var width = tip.offsetWidth, height = tip.offsetHeight;
    var left = Math.min(Math.max(8, box.left + box.width / 2 - width / 2), viewWidth - width - 8);
    var top = box.top - height - 8;
    if (top < 8) top = Math.min(box.bottom + 8, viewHeight - height - 8);
    tip.style.left = Math.round(left) + "px";
    tip.style.top = Math.round(Math.max(8, top)) + "px";
  }

  function showTip(anchor, content) {
    if (!tip) {
      tip = el("div", { class: "tip", "aria-hidden": "true" });
      document.body.appendChild(tip);
    }
    clear(tip);
    append(tip, content);
    tip.hidden = false;
    if (tipAnchor && tipAnchor !== anchor) tipAnchor.classList.remove("active");
    tipAnchor = anchor;
    anchor.classList.add("active");
    placeTip();
  }

  function hideTip() {
    if (tip) tip.hidden = true;
    if (tipAnchor) tipAnchor.classList.remove("active");
    tipAnchor = null;
  }

  /** Did the keyboard move the focus here? A click, a tap or a closing sheet do not count. */
  function keyboardFocus(node) {
    try { return node.matches(":focus-visible"); } catch (err) { return true; } // older browsers
  }

  /**
   * Hover and keyboard focus open the readout of the marks inside `container`; so does
   * a tap, unless `tapOpens` is false because a tap does something else there.
   */
  function attachTips(container, selector, build, tapOpens) {
    function target(event) { return event.target.closest ? event.target.closest(selector) : null; }
    container.addEventListener("pointerover", function (event) {
      var node = target(event);
      if (node && event.pointerType === "mouse") showTip(node, build(node));
    });
    container.addEventListener("pointerout", function (event) {
      if (event.pointerType === "mouse") hideTip();
    });
    container.addEventListener("focusin", function (event) {
      var node = target(event);
      if (node && keyboardFocus(node)) showTip(node, build(node));
    });
    container.addEventListener("focusout", hideTip);
    if (tapOpens === false) return;
    container.addEventListener("click", function (event) {
      var node = target(event);
      if (!node) return;
      // A second tap on the same mark closes its readout. "Same" is judged by what was
      // open when the finger went down.
      if (lastPointer !== "mouse" && openAtPointerDown === node) hideTip();
      else showTip(node, build(node));
    });
  }

  var openAtPointerDown = null;
  document.addEventListener("pointerdown", function (event) {
    lastPointer = event.pointerType || "mouse";
    openAtPointerDown = tip && !tip.hidden ? tipAnchor : null;
    var inside = event.target.closest && event.target.closest(".day, .group");
    if (tipAnchor && !inside) hideTip();
  });
  document.addEventListener("keydown", function (event) {
    openAtPointerDown = null;
    if (event.key === "Escape") hideTip();
  });
  // Focusing a day with the keyboard scrolls it into view: follow it instead of closing.
  window.addEventListener("scroll", placeTip, { passive: true });
  window.addEventListener("resize", placeTip);
  // Bars change width with the window, so what fits inside them does too.
  var refit = 0;
  window.addEventListener("resize", function () {
    if (!state || !state.family) return;
    cancelAnimationFrame(refit);
    refit = requestAnimationFrame(fitLabels);
  });

  /* ---------- shared pieces ---------- */

  /** The house on show (a list, because the sections are written for any number of houses). */
  function visible() {
    return state.props.filter(function (prop) { return prop.id === state.house; });
  }
  function readable() { return visible().filter(function (prop) { return !prop.missing; }); }

  function segmented(name, label, options, current, onPick) {
    return el("div", { class: "seg", role: "radiogroup", "aria-label": label }, options.map(function (option) {
      var input = el("input", {
        type: "radio", name: name, value: String(option.id), "data-key": name + ":" + option.id,
        checked: option.id === current
      });
      input.addEventListener("change", function () { onPick(option.id, name + ":" + option.id); });
      // A house is told by its photo where it has one (ringed in its colour), by its colour alone otherwise.
      var mark = option.index === undefined ? null
        : option.photo ? el("img", { class: "thumb", src: option.photo, alt: "", decoding: "sync" }) : el("i", { class: "swatch" });
      var face = el("span", option.index === undefined ? null : { class: "p" + option.index }, mark, option.label);
      return el("label", null, input, face);
    }));
  }

  // "Bloccata" = dates closed to sale by the owner or the manager, with nobody booked.
  var STATE_TEXT = { free: "Libera", booking: "Ospiti", closed: "Bloccata", unknown: "Dato non disponibile" };

  function guestsLabel(count) { return count === 1 ? "1 ospite" : count + " ospiti"; }
  /** "Airbnb · 4 ospiti", or whatever part of it the portal provides. */
  function stayDetails(stay) {
    var parts = [];
    if (stay.channel) parts.push(stay.channel);
    if (stay.guests !== null && stay.guests !== undefined) parts.push(guestsLabel(stay.guests));
    return parts.join(" · ");
  }

  /**
   * Words for one house on one calendar day (tooltip and screen reader share them).
   * Hours are spelled out: a stay runs from the house's check-in time on its first day
   * to its check-out time on its last, which is what the bars draw.
   */
  function describe(prop, day) {
    var info = L.dayInfo(prop, day), hours = prop.hours;
    var detail = "";
    if (info.state === "free") {
      var status = L.nightStatus(prop, day);
      var parts = [];
      if (info.leaving) parts.push("dalle " + hours.checkOut + " (check-out al mattino)");
      parts.push(status.open ? "nessuna prenotazione successiva"
        : "fino alle " + hours.checkIn + " di " + dayLabel(status.until) + ", " + nights(status.until - day));
      detail = parts.join(", ");
    } else if (info.state === "booking" || info.state === "closed") {
      var stay = info.night;
      detail = "dalle " + hours.checkIn + " di " + dayLabel(stay.start) + " alle " + hours.checkOut + " di " +
        dayLabel(stay.end) + ", " + nights(stay.end - stay.start);
      if (stayDetails(stay)) detail += ", " + stayDetails(stay);
      if (stay.start === day && info.leaving) {
        detail += ". Cambio in giornata: uscita entro le " + hours.checkOut + ", ingresso dalle " + hours.checkIn;
      }
    }
    return { status: STATE_TEXT[info.state], detail: detail };
  }

  /* ---------- the family's own entries ----------
   * Anyone who can open the page can say who uses a house and when. Entries are a
   * diary, not bookings: nothing is closed on the manager's system, and every entry
   * says whether its nights are really blocked there.
   */

  var ME = "casecal.me", MINE = "casecal.family", HOUSE = "casecal.house";
  var STORE_MESSAGES = {
    offline: "Connessione assente: le modifiche non si possono leggere né salvare.",
    token: "Il token del registro di famiglia è scaduto o è stato revocato: finché non viene rinnovato le modifiche non sono disponibili.",
    denied: "GitHub ha rifiutato la richiesta: il token del registro di famiglia non ha più i permessi necessari, oppure il registro è stato rimosso.",
    limit: "Troppe richieste a GitHub in poco tempo: riprova tra qualche minuto.",
    server: "GitHub non ha risposto correttamente: riprova tra poco."
  };
  function storeMessage(error) { return STORE_MESSAGES[error && error.code] || STORE_MESSAGES.server; }

  function browserStorage() { try { return window.localStorage; } catch (err) { return null; } }
  function myName() { try { return localStorage.getItem(ME) || ""; } catch (err) { return ""; } }
  function rememberName(name) { try { localStorage.setItem(ME, name); } catch (err) { /* private mode */ } }
  // The family this device last wrote a period for: the next one starts from there.
  function myFamily() { try { return localStorage.getItem(MINE) || ""; } catch (err) { return ""; } }
  function rememberFamily(name) { try { localStorage.setItem(MINE, name); } catch (err) { /* private mode */ } }
  // The house this device looked at last: the page opens on it.
  function lastHouse() { try { return localStorage.getItem(HOUSE) || ""; } catch (err) { return ""; } }
  function rememberHouse(id) { try { localStorage.setItem(HOUSE, id); } catch (err) { /* private mode */ } }

  function familyView() {
    return JSON.stringify(L.entriesOf(state.entries).map(L.entryRecord)) + state.sync.phase + state.sync.code;
  }
  function focusedKey() {
    return document.activeElement && document.activeElement.getAttribute
      ? document.activeElement.getAttribute("data-key") : null;
  }

  var refreshing = null;
  /** Read what has been written to the log since the page was built or last read. */
  function refreshEntries() {
    if (!state || !state.store) return Promise.resolve();
    if (refreshing) return refreshing;
    var session = state, shown = familyView();
    refreshing = session.store.list(session.cursor).then(function (comments) {
      return Promise.all(comments.map(function (comment) {
        return C.decodeEvent(session.familyKey, comment.body);
      })).then(function (events) {
        session.entries = L.foldEvents(events.filter(Boolean), session.entries);
        if (comments.length) session.cursor = comments[comments.length - 1].id;
        session.sync = { phase: "ready", code: null };
      });
    }).catch(function (error) {
      session.sync = { phase: "error", code: (error && error.code) || "server" };
    }).then(function () {
      refreshing = null;
      // Redraw only if something changed, and never for a page that has since been locked.
      if (state === session && familyView() !== shown) render(focusedKey());
    });
    return refreshing;
  }

  /** Write one change; it shows at once and is then confirmed by reading the log again. */
  function saveEvent(event) {
    var session = state;
    return C.encodeEvent(session.familyKey, event).then(function (body) {
      return session.store.append(body);
    }).then(function () {
      session.entries = L.foldEvents([event], session.entries);
      session.sync = { phase: "ready", code: null };
      if (state !== session) return;
      render();
      // A read already under way may have started before this write: let it finish,
      // then read again, so that the log's own order has the last word.
      (refreshing || Promise.resolve()).then(refreshEntries);
    });
  }

  /* ---------- update on demand ----------
   * The nightly job also starts whenever the owner's token writes to the family log
   * (nightly.yml, issue_comment). Asking for an update is therefore one more encrypted
   * event in the log, of a kind that changes no entry ("sync": skipped by every fold).
   * The page then watches its own address until the site carries a build newer than the
   * one on show, and reloads: the remembered key opens the new page without the password. */
  var UPDATE = "casecal.update";       // this device's pending request: { asked, after }
  var UPDATE_POLL = 30000;             // how often the published page is checked
  var UPDATE_WAIT = 20 * 60 * 1000;    // after this, stop waiting and say so
  var UPDATE_PROBE = "aggiornamento";  // marks the check, which the service worker leaves alone
  var updating = { phase: "idle", code: null }; // idle | asking | waiting | late | error
  var updateTimer = null;

  function updateRequest() {
    try {
      var saved = JSON.parse(localStorage.getItem(UPDATE) || "null");
      return saved && typeof saved.asked === "number" && typeof saved.after === "string" ? saved : null;
    } catch (err) { return null; }
  }
  function rememberUpdate(request) {
    try {
      if (request) localStorage.setItem(UPDATE, JSON.stringify(request)); else localStorage.removeItem(UPDATE);
    } catch (err) { /* private mode: the wait lasts as long as this page */ }
  }

  /** Whether the page can ask for an update: only where the log is GitHub's (not the demo's). */
  function canUpdate() { return !!(state && state.store && state.store.kind === "github" && state.familyKey); }

  /** Calendar build time and panel from the same encrypted page. Each has its own timestamp. */
  function publishedBuild(key) {
    return fetch("./?" + UPDATE_PROBE + "=" + Date.now(), { cache: "no-store" }).then(function (response) {
      if (!response.ok) return null;
      return response.text();
    }).then(function (text) {
      if (!text) return null;
      var node = new DOMParser().parseFromString(text, "text/html").getElementById("casecal-data");
      if (!node) return null;
      return C.unlock(JSON.parse(node.textContent), key).then(function (opened) {
        // A page this key cannot open was built under a new password: reloading asks for it.
        return opened ? { generatedAt: Date.parse(opened.family.generated_at), status: opened.family.status }
          : { generatedAt: Infinity };
      });
    }).catch(function () { return null; });
  }

  function stopWatching() {
    if (updateTimer) clearTimeout(updateTimer);
    updateTimer = null;
  }

  /** Look once at the page online; reload if it is the newer build, else check again later. */
  var checking = null;
  function checkUpdate() {
    var session = state, request = updateRequest();
    if (updating.phase !== "waiting" || !request || checking) return checking;
    stopWatching();
    checking = publishedBuild(session.familyKey).then(function (built) {
      checking = null;
      if (state !== session || updating.phase !== "waiting") return;
      if (built !== null && built.generatedAt > Date.parse(request.after)) {
        rememberUpdate(null);
        location.reload();
      } else if (Date.now() - request.asked > UPDATE_WAIT) {
        rememberUpdate(null);
        updating = { phase: "late", code: null };
        render(focusedKey());
      } else {
        watchLater();
      }
    });
    return checking;
  }
  /** The next look, in a while; a page in the background waits until it is looked at again. */
  function watchLater() {
    stopWatching();
    updateTimer = setTimeout(function () { if (!document.hidden) checkUpdate(); else watchLater(); }, UPDATE_POLL);
  }

  /** Pick up this device's pending request, if any, when a page is opened or one is made. */
  function watchUpdate() {
    stopWatching();
    var request = updateRequest();
    if (!canUpdate() || !request) return;
    if (Date.parse(state.family.generated_at) > Date.parse(request.after)) {
      rememberUpdate(null); // this page is already the newer build
      return;
    }
    if (Date.now() - request.asked > UPDATE_WAIT) {
      rememberUpdate(null);
      updating = { phase: "late", code: null };
      return;
    }
    updating = { phase: "waiting", code: null };
    watchLater();
  }

  /** Ask for the managers' portals to be read again now, instead of tonight. */
  function askUpdate() {
    if (!canUpdate() || updating.phase === "asking" || updating.phase === "waiting") return;
    var session = state;
    updating = { phase: "asking", code: null };
    render("update");
    var event = { t: "sync", by: myName(), at: new Date().toISOString().replace(/\.\d+Z$/, "Z") };
    C.encodeEvent(session.familyKey, event).then(function (body) {
      return session.store.append(body);
    }).then(function () {
      rememberUpdate({ asked: Date.now(), after: session.family.generated_at });
      if (state !== session) return;
      watchUpdate();
      render("update");
    }).catch(function (error) {
      if (state !== session) return;
      updating = { phase: "error", code: (error && error.code) || "server" };
      render("update");
    });
  }

  function updateButton() {
    if (!canUpdate()) return null;
    var busy = updating.phase === "asking" || updating.phase === "waiting";
    return el("button", {
      class: "btn quiet", type: "button", "data-key": "update", disabled: busy || null, onclick: askUpdate,
      title: "Rilegge subito i portali dei gestori, senza aspettare il prossimo aggiornamento"
    }, icon("refresh"), busy ? "In corso…" : "Aggiorna ora");
  }

  function updateLine() {
    if (updating.phase === "asking") return el("p", { class: "meta", role: "status", text: "Invio della richiesta…" });
    if (updating.phase === "waiting") {
      return el("p", { class: "meta", role: "status",
        text: "Aggiornamento in corso: la pagina si ricarica da sola appena è pronta (di solito 3–5 minuti)." });
    }
    if (updating.phase === "late") {
      return el("p", { class: "meta", role: "status",
        text: "L'aggiornamento non è ancora stato pubblicato: riprova più tardi, oppure attendi quello automatico." });
    }
    if (updating.phase === "error") {
      return el("p", { class: "meta", role: "alert", text: "Richiesta non inviata. " + STORE_MESSAGES[updating.code] });
    }
    return null;
  }

  // An open tab can outlive a cloud outage. Pick up newer panel readings without
  // reloading the calendar, touching the diary or asking the device to do anything.
  var PANEL_POLL = 15 * 60 * 1000;
  function refreshPanel() {
    var session = state, now = Date.now();
    if (document.hidden || !session.family || !session.family.status || !session.familyKey ||
        location.protocol === "file:" || (session.family.demo && !canUpdate()) ||
        updating.phase === "waiting" || updating.phase === "asking" || now < session.nextPanelCheck) return;
    session.nextPanelCheck = now + PANEL_POLL;
    publishedBuild(session.familyKey).then(function (built) {
      if (state !== session) return;
      if (built && built.status && Date.parse(built.status.checked_at) > Date.parse(session.family.status.checked_at)) {
        session.family.status = built.status;
      }
      // Re-evaluate the age of the last reading even while the network is down.
      var current = root.querySelector(".panel"), panel = current && controlPanel();
      if (panel) current.replaceWith(panel);
    });
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) return;
    refreshEntries();
    refreshPanel();
    checkUpdate(); // back on the page: no need to wait for the next check
  });
  setInterval(function () { if (!document.hidden) refreshEntries(); }, 90000);
  setInterval(refreshPanel, PANEL_POLL);

  /* A sheet is a modal dialog laid over the page; it lives outside the redrawn area.
   * The page may be redrawn while a sheet is open, so what opened it is remembered
   * by key, not by node, and gets the focus back when the sheet closes. */
  var sheet = null, sheetOpener = null;

  function dropSheet() {
    var open = sheet;
    sheet = null;
    sheetOpener = null;
    if (!open) return;
    if (open.open) open.close();
    open.remove();
  }

  function closeSheet() {
    var opener = sheetOpener;
    dropSheet();
    focusByKey(opener);
  }

  function openSheet(title, body) {
    // A sheet opened from another one returns to where the first was opened.
    var opener = sheet ? sheetOpener : focusedKey();
    dropSheet();
    hideTip();
    var dialog = el("dialog", { class: "sheet", "aria-label": title },
      el("div", { class: "sheet-head" }, el("h2", { text: title }),
        el("button", { class: "btn quiet", type: "button", text: "Chiudi", onclick: closeSheet })),
      body);
    dialog.addEventListener("close", function () { if (sheet === dialog) closeSheet(); }); // Esc
    dialog.addEventListener("click", function (event) { if (event.target === dialog) closeSheet(); }); // backdrop
    document.body.appendChild(dialog);
    sheet = dialog;
    sheetOpener = opener;
    dialog.showModal();
  }

  var ENTRY_STATE = {
    blocked: { icon: "free", text: "Bloccata sul portale" },
    pending: { icon: "warning", text: "Da far bloccare al gestore" },
    conflict: { icon: "critical", text: "Ci sono ospiti in quelle date" },
    unknown: { icon: "unknown", text: "Non verificabile sul portale" }
  };

  function runsText(runs) {
    return runs.map(function (run) { return shortLabel(run.start) + " → " + shortLabel(run.end); }).join(", ");
  }

  function entryStateLine(status) {
    var look = ENTRY_STATE[status.state];
    var extra = status.state === "pending" ? "ancora in vendita: " + runsText(status.open)
      : status.state === "conflict" ? "da " + dayLabel(status.guests.start) + " a " + dayLabel(status.guests.end)
      : status.state === "unknown" && status.open.length ? "il portale non pubblica ancora queste date: " + runsText(status.open)
      : status.state === "unknown" ? "il portale di questa casa non è stato letto"
      : "";
    return el("p", { class: "entry-state" }, icon(look.icon),
      el("span", null, el("strong", { text: look.text }), extra ? el("span", { class: "sub", text: extra }) : null));
  }

  function entryItem(entry, prop) {
    return el("li", { class: "entry" },
      el("div", { class: "entry-who" }, el("strong", { class: "who " + state.palette.forName(entry.who).tone, text: entry.who }),
        entry.portal ? el("span", { class: "sub", text: "Proprietari · Krossbooking" })
          : entry.by ? el("span", { class: "sub", text: "segnato da " + entry.by }) : null),
      el("div", { class: "entry-dates", text: dayLabel(entry.start) + " → " + dayLabel(entry.end) +
        " · " + nights(entry.end - entry.start) }),
      entry.note ? el("div", { class: "entry-note", text: entry.note }) : null,
      entryStateLine(L.entryStatus(entry, prop)),
      state.store && !entry.portal ? el("button", {
        class: "btn", type: "button", "data-key": "entry:" + entry.id, text: "Modifica",
        onclick: function () { entrySheet(entry, null); }
      }) : null);
  }

  function houseById(id) {
    return state.props.filter(function (prop) { return prop.id === id; })[0] || null;
  }

  function field(id, labelText, control) {
    return el("div", { class: "field" }, el("label", { for: id, text: labelText }), control);
  }

  /** The form that adds an entry (`entry` null, `draft` gives house and dates) or changes one. */
  function entrySheet(entry, draft) {
    var start = entry || draft;
    // Every house, also one whose portal could not be read: the diary does not depend on it.
    var house = el("select", { class: "input", id: "entry-house" }, state.props.map(function (prop) {
      var option = el("option", { value: prop.id, text: prop.label });
      option.selected = prop.id === start.prop;
      return option;
    }));
    var from = el("input", {
      class: "input", id: "entry-from", type: "date", required: true, min: "2000-01-01", max: "2099-12-31",
      value: L.ymd(start.start)
    });
    var to = el("input", {
      class: "input", id: "entry-to", type: "date", required: true, min: "2000-01-02", max: "2100-01-01",
      value: L.ymd(start.end)
    });
    var groups = state.groups, OTHER = "\u0000altro"; // a value no name can have
    var known = {};
    L.entriesOf(state.entries).forEach(function (other) {
      if (groups.indexOf(other.who) < 0) known[other.who] = true;
    });
    // With a list of families the choice is one of them or "Altro"; a new period
    // starts from the family this device wrote for last time.
    var picked = !groups.length ? OTHER
      : entry ? (groups.indexOf(entry.who) >= 0 ? entry.who : OTHER)
      : (groups.indexOf(myFamily()) >= 0 ? myFamily() : null);
    var who = el("input", {
      class: "input", id: "entry-who", type: "text", maxlength: "80", autocomplete: "off",
      list: "entry-people", value: entry && picked === OTHER ? entry.who : "",
      placeholder: groups.length ? "Scrivi chi usa la casa" : "Es. Marco e Giulia",
      "aria-label": groups.length ? "Chi usa la casa: altro" : null
    });
    var choices = groups.length ? el("div", { class: "choices", role: "radiogroup", "aria-labelledby": "entry-who-label" },
      groups.concat([OTHER]).map(function (value, index) {
        var input = el("input", { type: "radio", name: "entry-who-choice", id: "entry-who-" + index });
        input.checked = value === picked;
        input.addEventListener("change", function () {
          picked = value;
          who.hidden = picked !== OTHER;
          if (picked === OTHER) who.focus();
          refreshPreview();
        });
        return el("label", null, input, el("span", {
          class: "who " + (value === OTHER ? "slate" : state.palette.forName(value).tone),
          text: value === OTHER ? "Altro" : value
        }));
      })) : null;
    who.hidden = picked !== OTHER;
    function whoValue() { return picked === OTHER ? who.value : (picked || ""); }
    var note = el("input", {
      class: "input", id: "entry-note", type: "text", maxlength: "200", autocomplete: "off",
      value: entry ? entry.note : ""
    });
    var me = el("input", {
      class: "input", id: "entry-me", type: "text", maxlength: "40", required: true, autocomplete: "given-name",
      value: myName()
    });
    var preview = el("p", { class: "preview", "aria-live": "polite" });
    var sharing = el("p", { class: "preview", "aria-live": "polite" });
    var error = el("p", { class: "error", role: "alert", hidden: true });
    var submit = el("button", { class: "btn primary", type: "submit", text: entry ? "Salva le modifiche" : "Salva" });
    var remove = entry ? el("button", { class: "btn danger", type: "button", text: "Elimina" }) : null;

    function candidate() {
      return {
        id: entry ? entry.id : null, prop: house.value, who: whoValue(),
        start: from.value ? L.dayFromYmd(from.value) : NaN, end: to.value ? L.dayFromYmd(to.value) : NaN
      };
    }
    function explain(check) {
      if (check.code === "who") return groups.length && picked === null ? "Scegli chi usa la casa." : "Scrivi chi usa la casa.";
      if (check.code === "dates") return "Controlla le date: il check-out deve essere dopo il check-in.";
      if (check.code === "long") {
        return "Un periodo può durare al massimo " + L.MAX_NIGHTS + " notti: per un uso più lungo inserisci più periodi.";
      }
      if (check.code === "guests") {
        return "In quelle date ci sono ospiti (da " + dayLabel(check.detail.start) + " a " + dayLabel(check.detail.end) + "): scegli altre date.";
      }
      return "Scegli una casa.";
    }
    /** Said before saving, not to stop it: who else has the house on some of those nights. */
    function sharedWith(others) {
      var listed = others.slice(0, 3).map(function (other) {
        return other.who + " (" + shortLabel(other.start) + " → " + shortLabel(other.end) + ")";
      });
      return "In quelle date c'è anche " + listed.join(", ") + (others.length > 3 ? " e altri" : "") + ": la casa sarà condivisa.";
    }
    function refreshPreview() {
      clear(preview);
      clear(sharing);
      var asked = candidate(), prop = houseById(asked.prop);
      if (!prop || isNaN(asked.start) || isNaN(asked.end)) return;
      // The name is checked on saving, not while the dates are being chosen.
      var check = L.checkEntry(Object.assign({}, asked, { who: asked.who.trim() || "-" }), state.props, state.entries);
      if (!check.ok) {
        append(preview, [icon("critical"), el("span", { text: explain(check) })]);
        return;
      }
      if (check.shared.length) append(sharing, [icon("info"), el("span", { text: sharedWith(check.shared) })]);
      var status = L.entryStatus(asked, prop);
      var when = "Dalle " + prop.hours.checkIn + " di " + dayLabel(asked.start) + " alle " + prop.hours.checkOut +
        " di " + dayLabel(asked.end) + ", " + nights(asked.end - asked.start) + ". ";
      if (status.state === "blocked") {
        append(preview, [icon("free"), el("span", null, when,
          el("strong", { text: "Date già bloccate sul portale:" }), " nessun ospite può prenotarle.")]);
      } else if (status.state === "unknown") {
        append(preview, [icon("unknown"), el("span", null, when,
          el("strong", { text: "Non verificabile:" }), status.open.length
            ? " il portale non pubblica ancora queste date (" + runsText(status.open) + "). Vanno controllate lì."
            : " il portale di questa casa non è stato letto. Le date vanno controllate lì.")]);
      } else {
        append(preview, [icon("warning"), el("span", null, when,
          el("strong", { text: "Date non ancora bloccate" }),
          " (" + runsText(status.open) + "): finché il gestore non le blocca, gli ospiti possono prenotarle.")]);
      }
    }
    function busy(on) {
      submit.disabled = on;
      if (remove) remove.disabled = on;
    }
    function fail(problem) {
      busy(false);
      showError(error, storeMessage(problem));
    }
    function stampNow() { return new Date().toISOString().replace(/\.\d+Z$/, "Z"); }

    from.addEventListener("change", function () {
      // Moving the check-in past the check-out keeps at least one night.
      var asked = candidate();
      if (!isNaN(asked.start) && !(asked.end > asked.start)) to.value = L.ymd(asked.start + 1);
    });
    [house, from, to].forEach(function (control) { control.addEventListener("change", refreshPreview); });
    [from, to].forEach(function (control) { control.addEventListener("input", refreshPreview); });

    var form = el("form", { class: "sheet-body form", novalidate: true },
      field("entry-house", "Casa", house),
      el("div", { class: "pair" }, field("entry-from", "Check-in", from), field("entry-to", "Check-out", to)),
      preview,
      groups.length
        ? el("div", { class: "field" }, el("span", { class: "label", id: "entry-who-label", text: "Chi usa la casa" }), choices, who)
        : field("entry-who", "Chi usa la casa", who),
      sharing,
      el("datalist", { id: "entry-people" }, Object.keys(known).sort().map(function (name) {
        return el("option", { value: name });
      })),
      field("entry-note", "Nota (facoltativa)", note),
      field("entry-me", "Il tuo nome", me),
      el("p", { class: "hint", text: "È un promemoria per la famiglia: le date le blocca il gestore, su richiesta." }),
      error,
      el("div", { class: "sheet-actions" }, submit, remove));

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      showError(error, "");
      var asked = candidate();
      var check = L.checkEntry(asked, state.props, state.entries);
      if (!check.ok) { showError(error, explain(check)); return; }
      var author = me.value.trim();
      if (!author) { showError(error, "Scrivi il tuo nome: serve agli altri per sapere chi ha segnato il periodo."); me.focus(); return; }
      // Only what the readers of the log accept is ever written to it.
      var record = L.validEntry({
        id: asked.id || L.entryId(crypto.getRandomValues(new Uint8Array(12))), prop: asked.prop,
        start: L.ymd(asked.start), end: L.ymd(asked.end),
        who: asked.who, note: note.value, by: author, at: stampNow()
      });
      if (!record) { showError(error, "Controlla i dati inseriti: nomi e nota non possono superare la lunghezza indicata."); return; }
      rememberName(author);
      if (groups.indexOf(record.who) >= 0) rememberFamily(record.who);
      busy(true);
      saveEvent(Object.assign({ t: "set" }, L.entryRecord(record))).then(done, fail);
    });

    if (remove) {
      remove.addEventListener("click", function () {
        if (!remove.classList.contains("armed")) { // a second click confirms
          remove.classList.add("armed");
          remove.textContent = "Conferma eliminazione";
          return;
        }
        busy(true);
        saveEvent({ t: "del", id: entry.id, by: me.value.trim(), at: stampNow() }).then(done, fail);
      });
    }

    openSheet(entry ? "Modifica periodo" : "Chi usa la casa", form);
    var mine = sheet;
    // Saved: close this sheet, unless it was closed meanwhile and another one is open.
    function done() { if (sheet === mine) closeSheet(); }
    refreshPreview();
    var first = entry ? submit : who.hidden ? form.querySelector(".choices input:checked, .choices input") : who;
    first.focus();
  }

  /** Everything about one day, with the ways to change it. */
  function daySheet(day, props) {
    var body = el("div", { class: "sheet-body" }, props.map(function (prop) {
      var words = describe(prop, day), info = L.dayInfo(prop, day);
      var touching = L.entriesOf(state.periods, prop.id).filter(function (entry) {
        return entry.start <= day && day <= entry.end;
      });
      // Also on a night another family already has: the house can be shared.
      var canAdd = state.store && (info.state === "free" || info.state === "closed");
      return el("div", { class: "sheet-house p" + prop.index },
        el("div", { class: "house-head" }, el("b", { class: "tag", text: prop.badge }), el("h3", { text: prop.label })),
        el("p", { class: "now" }, icon(info.state),
          el("span", null, el("strong", { text: words.status }), words.detail ? " · " + words.detail : "")),
        touching.length ? el("ul", { class: "entries" }, touching.map(function (entry) { return entryItem(entry, prop); })) : null,
        canAdd ? el("button", {
          class: "btn", type: "button",
          text: info.state === "closed" ? "Segna chi la usa" : "Segna un periodo da questo giorno",
          onclick: function () { entrySheet(null, L.draftPeriod(prop, day, state.periods)); }
        }) : null);
    }));
    openSheet(F.long.format(dateOf(day)), body);
  }

  function syncLine() {
    if (!state.store) return el("p", { class: "hint", text: "Le modifiche non sono attive su questa pagina." });
    if (state.store.kind === "local") {
      return el("p", { class: "hint", text: "Versione dimostrativa: le modifiche restano su questo dispositivo." });
    }
    if (state.sync.phase === "error") {
      return el("p", { class: "now" }, icon("warning"), el("span", null,
        el("strong", { text: "Modifiche recenti non lette." }), " " + STORE_MESSAGES[state.sync.code] + " ",
        el("button", { class: "btn quiet", type: "button", "data-key": "sync-retry", text: "Riprova", onclick: refreshEntries })));
    }
    return state.sync.phase === "ready" ? null : el("p", { class: "hint", text: "Lettura delle modifiche…" });
  }

  /** Who uses each house: the list everyone can add to and change. */
  /** The family's periods of a house that are not known to be blocked on the portal, with their standing. */
  function openPeriods(prop) {
    var open = [];
    L.entriesOf(state.entries, prop.id).forEach(function (entry) {
      if (entry.end <= state.today) return;
      var status = L.entryStatus(entry, prop);
      if (status.state !== "conflict" && status.open.length) open.push({ entry: entry, status: status });
    });
    return open;
  }

  /**
   * What to do about a house's periods still to be blocked: ask its manager, with the
   * message written, and look at the portal. Null when there is nothing to ask.
   */
  function blockActions(prop) {
    if (prop.missing) return null;
    var open = openPeriods(prop);
    if (!open.length) return null;
    var raw = state.owner && state.owner.properties.filter(function (candidate) { return candidate.id === prop.id; })[0];
    var url = raw && raw.portal_url;
    return [
      // WhatsApp opens with the message written and asks which chat to send it to: the
      // page knows no number and sends nothing itself.
      el("a", {
        class: "btn whatsapp", "data-key": "ask:" + prop.id, target: "_blank", rel: "noopener noreferrer",
        href: "https://wa.me/?text=" + encodeURIComponent(blockRequest(open, prop.hours)), text: "Chiedi il blocco su WhatsApp"
      }),
      typeof url === "string" && url.indexOf("https://") === 0
        ? el("a", { class: "btn portal", href: url, target: "_blank", rel: "noopener noreferrer", text: "Controlla sul portale di " + prop.label })
        : null
    ];
  }

  function familySection() {
    var props = visible(); // also a house whose portal could not be read: its notes are still there
    if (!props.length) return null;
    var groups = props.map(function (prop) {
      return { prop: prop, entries: L.entriesOf(state.periods, prop.id).filter(function (entry) { return entry.end > state.today; }) };
    });
    var any = groups.some(function (group) { return group.entries.length; });
    if (!state.store && !any) return null; // a read-only page with nothing to show
    var first = readable()[0] || props[0];
    return el("section", { class: "card people", "data-sync": state.sync.phase },
      el("div", { class: "section-head" }, el("h2", { text: "Chi usa la casa" }),
        el("div", { class: "actions" },
          props.map(blockActions),
          state.store ? el("button", {
            class: "btn primary", type: "button", "data-key": "family-add", text: "Aggiungi un periodo",
            onclick: function () {
              entrySheet(null, L.draftPeriod(first, L.firstOpenDay(first, state.today, state.periods), state.periods));
            }
          }) : null)),
      el("p", { class: "hint", text: "Per riservare la casa, chiedi al gestore di bloccare le date." }),
      syncLine(),
      el("div", { class: "stays" }, groups.map(function (group) {
        return el("div", { class: "p" + group.prop.index },
          el("h3", null, el("i", { class: "swatch" }), group.prop.label),
          group.entries.length
            ? el("ul", { class: "entries" }, group.entries.map(function (entry) { return entryItem(entry, group.prop); }))
            : el("p", { class: "empty", text: "Nessun periodo inserito." }));
      })));
  }

  /**
   * For the owner: the nights family members are counting on that are not known to be
   * blocked. Blocking is the manager's job, asked for by hand: the buttons that do so are
   * beside the family's periods (see blockActions).
   */
  /**
   * The message that asks a house's manager to block the periods still open, as its owner
   * sends it to the manager's group: the words are the owner's own, the dates are whole
   * periods (the day of arrival and the day of leaving), each said once.
   */
  function blockRequest(open, hours) {
    var periods = [];
    open.forEach(function (item) {
      var line = "* Check-in " + F.numeric.format(dateOf(item.entry.start)) + " dalle " + hours.checkIn +
        " · Check-out " + F.numeric.format(dateOf(item.entry.end)) + " entro le " + hours.checkOut;
      if (periods.indexOf(line) < 0) periods.push(line);
    });
    return "Buongiorno,\nvorremmo bloccare i seguenti periodi per uso famiglia:\n\n" + periods.join("\n") +
      "\n\nDateci conferma di ricezione,\nGrazie";
  }

  function closingList(props) {
    var groups = props.map(function (prop) {
      return { prop: prop, open: openPeriods(prop) };
    }).filter(function (group) { return group.open.length; });
    if (!groups.length) return null;
    return el("div", { class: "todo" },
      el("h3", null, icon("warning"), "Da far bloccare al gestore"),
      groups.map(function (group) {
        return el("div", { class: "p" + group.prop.index },
          el("h4", null, el("i", { class: "swatch" }), group.prop.label),
          el("ul", { class: "plain" }, group.open.map(function (item) {
            return el("li", { text: runsText(item.status.open) + " · " + item.entry.who +
              (item.status.state === "unknown" ? " · da verificare: il portale non pubblica ancora queste date" : "") });
          })));
      }));
  }

  /* ---------- sections ---------- */

  function header() {
    return el("header", { class: "top" },
      el("div", null,
        el("h1", { text: state.family.title || genericTitle }),
        el("p", { class: "meta", text: "Aggiornato " + stamp(Date.parse(state.family.generated_at)) + " · si aggiorna ogni 3 ore circa" }),
        updateLine()),
      el("div", { class: "top-actions" }, updateButton(),
        el("button", { class: "btn quiet", type: "button", onclick: lock }, icon("lock"), "Blocca")));
  }

  function banner(kind, iconName, title, text) {
    return el("div", { class: "banner " + kind, role: kind === "demo" ? null : "alert" },
      icon(iconName), el("p", null, el("strong", { text: title }), " " + text));
  }

  function banners() {
    var out = [];
    var generated = Date.parse(state.family.generated_at);
    var fresh = L.freshness(generated, state.props, Date.now());
    function label(id) {
      return state.props.filter(function (prop) { return prop.id === id; })[0].label;
    }
    if (state.family.demo) {
      out.push(banner("demo", "unknown", "Versione dimostrativa.", "Date e importi sono inventati."));
    }
    if (fresh.stale) {
      out.push(banner("critical", "critical", "Dati non aggiornati.",
        "L'ultimo aggiornamento riuscito è " + stamp(generated, true) +
        ": l'aggiornamento automatico non sta funzionando. Non fare affidamento su queste disponibilità."));
    }
    fresh.lagging.forEach(function (id) {
      var prop = state.props.filter(function (p) { return p.id === id; })[0];
      out.push(banner("warning", "warning", label(id) + ": dati non aggiornati.",
        "Il portale del gestore non ha risposto all'ultimo aggiornamento; i dati sono " +
        stamp(prop.fetchedAt, true) + "."));
    });
    fresh.missing.forEach(function (id) {
      out.push(banner("critical", "critical", label(id) + ": dati non disponibili.",
        "Il portale del gestore non è stato letto, quindi questa casa non compare nel calendario."));
    });
    return out;
  }

  // The tabs that are not a house (a house's id has no such characters).
  var PNL = "p&l", RULES = "rules&", VIDEOS = "videos&";

  /** The cost sheets the profit and loss is drawn from; none where the owner keeps no such sheet. */
  function pnlSheets() { return state.owner ? L.costSheets(state.owner.costs) : []; }

  /** The paragraphs of the house rules; none where the owner keeps no such document. */
  function ruleBlocks() {
    var rules = state.family && state.family.rules;
    return rules && Array.isArray(rules.blocks) ? rules.blocks : [];
  }

  /** One tab per house, then the shared views that have data. */
  function houseTabs() {
    var options = views();
    if (options.length < 2) return null;
    var withExtra = options.some(function (option) { return option.index === undefined; });
    return el("div", { class: "views" }, segmented("house", withExtra ? "Vista" : "Casa", options, currentView(), showView));
  }

  /** Remember the last house even when switching to a shared view. */
  function showView(id, key) {
    state.extra = id === PNL || id === RULES || id === VIDEOS ? id : null;
    if (!state.extra) {
      state.house = id;
      rememberHouse(id);
    }
    render(key);
  }

  /** The tab order is also the swipe order. */
  function views() {
    var all = state.props.map(function (prop) {
      return { id: prop.id, label: prop.label, index: prop.index, photo: prop.photo };
    });
    if (pnlSheets().length) all.push({ id: PNL, label: "P&L" });
    if (ruleBlocks().length) all.push({ id: RULES, label: "Regole" });
    if (state.videoGroups.length) all.push({ id: VIDEOS, label: "Video" });
    return all;
  }

  function currentView() { return state.extra || state.house; }

  /* A finger drawn across the page turns to the next view, as it would the pages of an app:
   * to the left for the one after, to the right for the one before. Not at the ends, not while
   * a form is open, and not where the finger is on something that scrolls sideways itself. */
  var stroke = null;

  function scrollsSideways(node) {
    for (; node && node !== root && node.nodeType === 1; node = node.parentNode) {
      if (/^(INPUT|TEXTAREA|SELECT)$/.test(node.tagName)) return true;
      var flow = getComputedStyle(node).overflowX;
      if ((flow === "auto" || flow === "scroll") && node.scrollWidth > node.clientWidth + 1) return true;
    }
    return false;
  }

  root.addEventListener("touchstart", function (event) {
    stroke = null;
    if (!state || !state.props || sheet || event.touches.length !== 1 || scrollsSideways(event.target)) return;
    stroke = { x: event.touches[0].clientX, y: event.touches[0].clientY, at: Date.now() };
  }, { passive: true });

  root.addEventListener("touchend", function (event) {
    var begun = stroke, touch = event.changedTouches[0];
    stroke = null;
    if (!begun || !touch) return;
    var across = touch.clientX - begun.x, down = touch.clientY - begun.y;
    // Long, quick and level: anything else is a scroll, or a tap that slipped.
    if (Math.abs(across) < 70 || Math.abs(across) < 2.5 * Math.abs(down) || Date.now() - begun.at > 700) return;
    var all = views().map(function (view) { return view.id; });
    var next = all.indexOf(currentView()) + (across < 0 ? 1 : -1);
    if (next < 0 || next >= all.length) return;
    showView(all[next]);
    window.scrollTo(0, 0);
  }, { passive: true });

  /* ---------- the control panel: WiFi, heating and cooling, the lake ---------- */

  var F1 = new Intl.NumberFormat(IT, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  var F1S = new Intl.NumberFormat(IT, { minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: "exceptZero" });
  var MODES = { heat: "riscaldamento", cool: "raffrescamento", auto: "automatico", dry: "deumidificazione", fan: "ventilazione" };
  var TRENDS = { rising: "In aumento", stable: "Stabile", falling: "In diminuzione" };

  /** One reading of the panel: what it is, what it says, and a dot whose colour repeats the words. */
  function gauge(tone, label, value, note, sub) {
    return el("div", { class: "gauge " + tone },
      el("p", { class: "label" }, label, sub ? el("span", { class: "sub", text: sub }) : null),
      el("p", { class: "value" }, el("i", { class: "dot", "aria-hidden": "true" }), el("span", { text: value })),
      note ? el("p", { class: "note", text: note }) : null);
  }

  function degrees(value) { return F1.format(value) + "°"; }

  function climateGauge(row) {
    var value = "Non rilevato", tone = "unknown", note = "L'app non ha risposto all'ultima lettura.";
    if (row.last) {
      value = "Dati non aggiornati"; tone = "warn";
      var last = row.last;
      note = "Ultima lettura " + stamp(last.at, true) + " · " +
        (last.state === "frost" ? "spento · antigelo" : last.state === "on" ? "acceso" : "spento");
      if (last.room !== null) note += " · in casa " + degrees(last.room);
      if (last.target !== null) note += " · impostato " + degrees(last.target);
    } else if (row.state === "offline") {
      value = "Non raggiungibile"; tone = "bad"; note = "L'unità non è collegata al suo servizio.";
    } else if (row.state === "off") {
      value = "Spento"; tone = "idle"; note = row.room !== null ? "In casa " + degrees(row.room) : null;
    } else if (row.state === "on" || row.state === "frost") {
      var frost = row.state === "frost";
      value = frost ? "Spento · antigelo" : "Acceso" + (row.mode ? " · " + MODES[row.mode] : "");
      tone = frost ? "idle" : "good";
      var parts = [];
      if (row.units > 1) parts.push(row.running + " di " + row.units + " zone");
      if (row.room !== null) parts.push("in casa " + degrees(row.room));
      if (row.target !== null) parts.push("impostato " + degrees(row.target));
      note = parts.length ? capital(parts.join(" · ")) : null;
    }
    return gauge(tone, row.label, value, note, row.app);
  }

  function lakeGauges(lake) {
    if (lake.level === null) {
      return [gauge("unknown", "Altezza del lago", "Non rilevata",
        "Il sito " + (lake.source || "dei laghi") + " non ha dato il livello all'ultima lettura.")];
    }
    var tone = lake.stage === "alarm" ? "bad" : lake.stage === "attention" ? "warn" : "good";
    var change = lake.change;
    var moving = change && Math.abs(change.cm) >= 0.05
      ? F1S.format(change.cm) + " cm in " + F.int.format(Math.round(change.hours)) + " ore"
      : change ? "Invariato in " + F.int.format(Math.round(change.hours)) + " ore" : null;
    // One box: level and trend as the value, the thresholds once (in the label), the rest in the note.
    var parts = [];
    if (moving) parts.push(moving);
    parts.push(lake.margin > 0 ? "mancano " + F1.format(lake.margin) + " cm all'attenzione"
      : lake.toAlarm > 0 ? "mancano " + F1.format(lake.toAlarm) + " cm all'allarme"
      : F1.format(-lake.toAlarm) + " cm sopra l'allarme");
    parts.push("letta " + stamp(lake.readAt));
    return [
      gauge(tone, "Altezza idrometrica",
        F1S.format(lake.level) + " cm" + (lake.trend ? " · " + TRENDS[lake.trend] : ""),
        capital(parts.join(" · ")),
        "soglie " + F.int.format(lake.attention) + " / " + F.int.format(lake.alarm) + " cm")
    ];
  }

  /* «Aggiorna ora»: the page cannot run the job itself, but it can leave a request where the
   * job looks. The request is one plain comment in the family's log, which is not an entry
   * and is skipped by whoever reads the log; it starts the panel's workflow (status.yml),
   * which removes it when it has published. Its going away is the sign to load the new page. */
  var PANEL_REQUEST = "casecal-aggiorna-pannello"; // the same words as in the two workflows
  var PANEL_POLL_MS = 8000, PANEL_WAIT_MS = 5 * 60000, PANEL_SETTLE_MS = 4000;
  var panelRun = null; // { phase: "waiting" } or { phase: "failed", code }

  function canAskPanel() { return !!(state.store && state.store.kind === "github"); }

  function askPanel() {
    if (!state || !canAskPanel() || (panelRun && panelRun.phase === "waiting")) return;
    var session = state, started = Date.now();
    function shown() { if (state === session) render("panel-refresh"); }
    panelRun = { phase: "waiting" };
    shown();
    session.store.append(PANEL_REQUEST).then(function (request) {
      return new Promise(function (resolve, reject) {
        (function wait() {
          setTimeout(function () {
            session.store.has(request.id).then(function (there) { return there; }, function (error) {
              // A connection that drops for a moment is not the end of the wait; a refused token is.
              if (error && error.code === "token") throw error;
              return true;
            }).then(function (there) {
              if (!there) resolve();
              else if (Date.now() - started > PANEL_WAIT_MS) reject({ code: "late" });
              else wait();
            }, reject);
          }, PANEL_POLL_MS);
        })();
      });
    }).then(function () {
      // Published a moment ago: give the site the time to serve the new page.
      setTimeout(function () { window.location.reload(); }, PANEL_SETTLE_MS);
    }, function (error) {
      panelRun = { phase: "failed", code: (error && error.code) || "server" };
      shown();
    });
  }

  /** Above everything else of a house: is the WiFi up, is the heating on, is the lake high. */
  function controlPanel() {
    var prop = visible()[0];
    var panel = prop ? L.panelOf(state.family.status, prop.id, Date.now()) : null;
    if (!panel) return null;
    var waiting = !!panelRun && panelRun.phase === "waiting";
    var lake = panel.lake;
    var wifi = panel.wifi && gauge(
      panel.wifi.state === "online" ? "good" : panel.wifi.state === "offline" ? "bad" : "unknown",
      "WiFi",
      panel.wifi.state === "online" ? "Online" : panel.wifi.state === "offline" ? "Offline" : "Non rilevato",
      panel.wifi.state === "online" ? "Le unità del clima sono collegate."
        : panel.wifi.state === "offline" ? "Nessuna unità del clima è raggiungibile: WiFi o corrente assenti."
        : "Nessuna app del clima ha risposto all'ultima lettura.",
      panel.wifi.label);
    return el("section", { class: "card panel p" + prop.index, "aria-label": "Pannello di controllo di " + prop.label },
      el("div", { class: "panel-head" },
        el("h2", { text: "Pannello di controllo" }),
        canAskPanel() ? el("button", { class: "btn quiet", type: "button", "data-key": "panel-refresh",
          disabled: waiting, onclick: askPanel }, waiting ? "In corso…" : "Aggiorna ora") : null,
        el("p", { class: "meta", text: panel.checkedAt === null ? "" : "Rilevato " + stamp(panel.checkedAt) + " · si aggiorna ogni ora" })),
      waiting ? el("p", { class: "meta panel-run", role: "status",
        text: "Richiesta inviata: la pagina si ricarica da sola tra circa un minuto." }) : null,
      panelRun && panelRun.phase === "failed" ? banner("warning", "warning", "Aggiornamento non riuscito.",
        panelRun.code === "late" ? "Non è ancora arrivato: riapri la pagina tra qualche minuto."
          : STORE_MESSAGES[panelRun.code] || STORE_MESSAGES.server) : null,
      lake && (lake.stage === "alarm" || lake.stage === "attention")
        ? banner(lake.stage === "alarm" ? "critical" : "warning", lake.stage === "alarm" ? "critical" : "warning",
          lake.stage === "alarm" ? "Lago in allarme." : "Lago alto.",
          lake.name + " a " + F1S.format(lake.level) + " cm sullo zero idrometrico: controllare l'ormeggio della barca.")
        : null,
      panel.stale ? banner("warning", "warning", "Pannello non aggiornato.",
        "L'ultima lettura è " + (panel.checkedAt === null ? "sconosciuta" : stamp(panel.checkedAt, true)) +
        ": questi stati possono non essere più veri.") : null,
      el("div", { class: "gauges" }, wifi, panel.climate.map(climateGauge), lake ? lakeGauges(lake) : null));
  }

  /** How far away a check-in is, in words. */
  function inDaysLabel(days) {
    return days === 0 ? "oggi" : days === 1 ? "domani" : "tra " + F.int.format(days) + " giorni";
  }

  /** One house: who is there and who is coming next, and nothing else. */
  function houseCard(prop) {
    // Everything about the house goes in `body`; beside it (above it on a phone) its photo,
    // so that which house this is can be seen before anything is read.
    var body = el("div", { class: "house-body" },
      el("div", { class: "house-head" }, el("i", { class: "swatch" }), el("h3", { text: prop.label }),
        prop.unit ? el("span", { class: "unit", text: prop.unit }) : null));
    var card = el("article", { class: "card house p" + prop.index + (prop.photo ? " with-photo" : "") },
      // Decoded before it is painted: the page is redrawn whole at every change, and a
      // picture that came a frame late would blink each time.
      prop.photo ? el("div", { class: "house-photo" },
        el("img", { src: prop.photo, alt: "Foto di " + prop.label, decoding: "sync" })) : null,
      body);
    if (prop.missing) {
      append(body, el("p", { class: "now" }, icon("unknown"),
        el("span", null, el("strong", { text: "Dati non disponibili" }), " · il portale del gestore non è stato letto")));
      return card;
    }
    append(body, el("h4", { text: "Prossimi ospiti" }));
    var guests = L.upcomingGuests(prop, state.today);
    if (!guests.length) {
      append(body, el("p", { class: "empty", text: "Nessun ospite in arrivo fino a " + shortLabel(prop.to - 1) + "." }));
      return card;
    }
    var expanded = !!state.allGuests[prop.id];
    var shown = expanded ? guests : guests.slice(0, GUESTS_SHOWN);
    // What the portal says about each stay, where it says anything: the channel, the number of guests.
    var withDetails = guests.some(function (guest) { return !!stayDetails(guest.stay); });
    var withChannel = guests.some(function (guest) { return !!guest.stay.channel; });
    var next = guests.filter(function (guest) { return !guest.current; })[0];
    // In a box that scrolls on its own: whatever the screen and the device's font, a
    // table too wide for the card must not make the whole page scroll sideways.
    append(body, el("div", { class: "scroll" }, el("table", { class: "rows" },
      el("thead", null, el("tr", null,
        el("th", { scope: "col" }, "Check-in", el("span", { class: "sub", text: "dalle " + prop.hours.checkIn })),
        el("th", { scope: "col" }, "Check-out", el("span", { class: "sub", text: "entro le " + prop.hours.checkOut })),
        el("th", { scope: "col", class: "num", text: "Notti" }),
        withDetails ? el("th", { scope: "col", text: withChannel ? "Canale" : "Ospiti" }) : null)),
      el("tbody", null, shown.map(function (guest) {
        var stay = guest.stay;
        var known = stay.guests !== null && stay.guests !== undefined;
        // The soonest arrival also says how far away it is; guests already there say so.
        var when = guest.current ? "in casa ora" : guest === next ? inDaysLabel(guest.inDays) : null;
        return el("tr", { class: guest.current ? "current" : null },
          // The year once, on the day the stay ends: twice, the row is too wide for a phone.
          el("td", { class: "date" }, startLabel(stay), when ? el("span", { class: "sub", text: when }) : null),
          el("td", { class: "date", text: dayLabel(stay.end) }),
          el("td", { class: "num", text: F.int.format(stay.end - stay.start) }),
          withDetails ? el("td", null, stay.channel || (known ? guestsLabel(stay.guests) : ""),
            stay.channel && known ? el("span", { class: "sub", text: guestsLabel(stay.guests) }) : null) : null);
      })))));
    if (guests.length > GUESTS_SHOWN) {
      var key = "guests:" + prop.id;
      append(body, el("button", {
        class: "btn quiet more", type: "button", "data-key": key, "aria-expanded": String(expanded),
        text: expanded ? "Mostra meno" : "Mostra tutti i " + guests.length + " soggiorni",
        onclick: function () { state.allGuests[prop.id] = !expanded; render(key); }
      }));
    }
    return card;
  }

  function availability() {
    return el("section", { class: "houses", "aria-label": "Prossimi ospiti" }, visible().map(houseCard));
  }

  function seriesLegend(props) {
    return el("div", { class: "legend" }, props.map(function (prop) {
      return el("span", { class: "p" + prop.index }, el("i", { class: "swatch" }), prop.label);
    }));
  }

  var GAP = 4; // px between day tiles; the stylesheet's --gap must say the same

  /**
   * A horizontal position in a row of `columns` day tiles, as the inside of a calc().
   * Tiles are separated by gaps, so the position is whole steps (a tile plus a gap)
   * plus a share of one tile.
   */
  function edge(position, isRightEdge, columns) {
    var at = L.cellPosition(position, isRightEdge);
    return at.cell + " * (100% + " + GAP + "px) / " + columns + " + " +
      at.part.toFixed(5) + " * (100% - " + ((columns - 1) * GAP) + "px) / " + columns;
  }
  function place(node, left, right, columns) {
    node.style.left = "calc(" + edge(left, false, columns) + ")";
    node.style.width = "calc((" + edge(right, true, columns) + ") - (" + edge(left, false, columns) + "))";
  }

  /** Match the bars of the selected house. Show exceptional states only when present. */
  function calendarKey(prop, runs) {
    function chip(kind, label) {
      return el("span", null, el("i", { class: "chip " + kind, "aria-hidden": "true" }), label);
    }
    var other = runs.some(function (run) {
      return run.entries.some(function (entry) { return state.palette.forName(entry.who).tone === "slate"; });
    });
    return el("div", { class: "key p" + prop.index },
      el("div", { class: "legend", role: "group", "aria-label": "Legenda del calendario" },
        chip("free", STATE_TEXT.free), chip("booking", STATE_TEXT.booking), chip("closed", STATE_TEXT.closed),
        state.palette.choices.map(function (choice) { return chip(choice.tone, choice.label); }),
        chip("pending", "Da bloccare"),
        other ? chip("slate", "Altro") : null,
        runs.some(function (run) { return run.state === "unknown"; }) ? chip("unknown", "Da verificare") : null,
        runs.some(function (run) { return run.state === "conflict"; }) ? chip("conflict", "Conflitto") : null),
      el("p", { class: "hours" }, "Check-in dalle ", el("strong", { text: prop.hours.checkIn }),
        " · Check-out entro le ", el("strong", { text: prop.hours.checkOut })));
  }

  /** Who in the family has the house on the night of `day`, in words; "" if nobody. */
  function familyWords(prop, day) {
    return L.entriesOf(state.periods, prop.id).filter(function (entry) {
      return entry.start <= day && day < entry.end;
    }).map(function (entry) {
      var kind = L.entryStatus(entry, prop).state;
      return "Uso famiglia: " + entry.who + (kind === "pending" ? " (da far bloccare al gestore)"
        : kind === "conflict" ? " (ci sono ospiti)" : kind === "unknown" ? " (non verificabile sul portale)" : "");
    }).join("; ");
  }

  function dayTip(day, props) {
    return [el("div", { class: "tip-title", text: F.long.format(dateOf(day)) })].concat(props.map(function (prop) {
      var words = describe(prop, day), family = familyWords(prop, day);
      return el("div", { class: "tip-row p" + prop.index },
        el("i", { class: "dash" }),
        el("span", null, el("strong", { text: words.status }), el("span", { class: "who", text: " · " + prop.label })),
        words.detail ? el("span", { class: "detail", text: words.detail }) : null,
        family ? el("span", { class: "detail fam", text: family }) : null);
    }));
  }

  /** What may be written inside a stay's bar, longest first; the first that fits is used. */
  function barLabels(stay) {
    if (stay.kind === "closed") return ["Bloccata"];
    var guests = stay.guests === null || stay.guests === undefined ? "" : guestsLabel(stay.guests);
    if (guests && stay.channel) return [guests + " · " + stay.channel, guests];
    return guests ? [guests] : (stay.channel ? [stay.channel] : []);
  }

  function monthBlock(month, props, focusDay, runs) {
    var first = L.dayOf(month.y, month.m, 1);
    var block = el("section", { class: "month" + (first + L.daysInMonth(month.y, month.m) <= state.today ? " past" : "") },
      el("h3", { text: F.month.format(dateOf(first)) }),
      el("div", { class: "dow", "aria-hidden": "true" }, DOW.map(function (letter) { return el("span", { text: letter }); })));
    L.monthWeeks(month.y, month.m).forEach(function (week) {
      var cells = el("div", { class: "cells" }, week.map(function (day, column) {
        if (day === null) return el("span", { class: "pad" });
        var spoken = F.long.format(dateOf(day)) + ". " + props.map(function (prop) {
          var words = describe(prop, day), family = familyWords(prop, day);
          return prop.label + ": " + words.status + (words.detail ? ", " + words.detail : "") + (family ? ". " + family : "");
        }).join(". ") + ".";
        return el("button", {
          type: "button", "data-day": String(day), "data-key": "day:" + day,
          tabindex: day === focusDay ? "0" : "-1", "aria-label": spoken,
          class: "day" + (column >= 5 ? " we" : "") + (day < state.today ? " past" : "") + (day === state.today ? " today" : "")
        }, el("span", { class: "n", text: String(L.parts(day).d) }));
      }));
      var lanes = el("div", { class: "lanes", "aria-hidden": "true" }, props.map(function (prop) {
        var segments = L.weekSegments(prop.stays, week, prop.hours.inAt, prop.hours.outAt);
        return el("div", { class: "lane p" + prop.index }, segments.map(function (segment) {
          var stay = segment.stay;
          var bar = el("div", {
            class: "bar " + (segment.kind === "closed" ? "closed" : "booking") + (segment.cutLeft ? " cut-l" : "") +
              (segment.cutRight ? " cut-r" : "") + (stay.end <= state.today ? " past" : ""),
            "data-stay": prop.index + ":" + stay.start, "data-from": String(stay.start), "data-to": String(stay.end)
          }, el("b", { class: "tag", text: prop.badge }), el("span", { class: "txt" }));
          bar.labels = barLabels(stay);
          place(bar, segment.left, segment.right, 7);
          return bar;
        }), familyBars(week, runs[prop.id]));
      }));
      block.appendChild(el("div", { class: "week" }, cells, lanes));
    });
    return block;
  }

  /**
   * The family's periods of one house in one week row; they sit over the bars beneath.
   * `runs` are the stretches worked out by L.familyRuns: where two periods share
   * nights there is one bar with both names, flush against the bars on either side.
   */
  function familyBars(week, runs) {
    return L.clipToWeek(runs, week).map(function (segment) {
      var run = segment.span, names = [];
      run.entries.forEach(function (entry) { if (names.indexOf(entry.who) < 0) names.push(entry.who); });
      var full = names.join(" + "), short = names.map(L.shortName).join(" + ");
      var people = names.map(state.palette.forName);
      var tones = people.map(function (person) { return person.tone; }).filter(function (tone, i, all) {
        return all.indexOf(tone) === i;
      });
      var initials = people.map(function (person) { return person.mark; }).join("+");
      var suffix = run.state === "pending" ? " · da bloccare" : run.state === "conflict" ? " · ci sono ospiti"
        : run.state === "unknown" ? " · da verificare" : "";
      var over = run.entries.every(function (entry) { return entry.end <= state.today; });
      var bar = el("div", {
        class: "bar family " + run.state + " " + tones[0] +
          (segment.cutLeft ? " cut-l" : run.joinLeft ? " join-l" : "") +
          (segment.cutRight ? " cut-r" : run.joinRight ? " join-r" : "") + (over ? " past" : ""),
        "data-stay": "family:" + run.entries.map(function (entry) { return entry.id; }).join("+"),
        "data-from": String(Math.floor(run.from + 1e-9)), "data-to": String(Math.floor(run.to + 1e-9)),
        title: full + suffix // a piece too short for words still says whose it is
      }, el("b", { class: "tag", text: initials }), el("span", { class: "txt" }));
      if (tones.length > 1) {
        // Horizontal bands show simultaneous use, without suggesting a change of occupant at midday.
        bar.style.setProperty("--shared", "linear-gradient(" + tones.map(function (tone, i) {
          return "var(--" + tone + ") " + (i * 100 / tones.length) + "% " + ((i + 1) * 100 / tones.length) + "%";
        }).join(", ") + ")");
      }
      // Longest first; the first that fits is written (see fitLabels).
      bar.labels = [full + suffix, full, short + suffix, short].filter(function (label, index, all) {
        return all.indexOf(label) === index;
      });
      place(bar, segment.left, segment.right, 7);
      return bar;
    });
  }

  /**
   * Write a label inside each stay's bar, but only where it really fits: text is
   * measured against the bar, never clipped. A stay drawn over several rows gets its
   * label once, on the first piece wide enough; a piece too short even for the
   * house's initial shows the bare bar. A family period is drawn over the manager's
   * bars, so those are labelled only in the part left in view before it.
   */
  function fitLabels() {
    var placed = {};
    var lanes = root.querySelectorAll(".months .lane");
    for (var l = 0; l < lanes.length; l++) {
      var bars = lanes[l].children, covers = [];
      for (var c = 0; c < bars.length; c++) {
        if (bars[c].classList.contains("family")) covers.push(bars[c].getBoundingClientRect());
      }
      for (var i = 0; i < bars.length; i++) fitLabel(bars[i], covers, placed);
    }
  }

  function fitLabel(bar, covers, placed) {
    var tag = bar.firstChild, text = bar.lastChild;
    text.textContent = "";
    tag.hidden = false;
    var room = bar.getBoundingClientRect();
    var limit = room.right, startCovered = false;
    if (!bar.classList.contains("family")) {
      covers.forEach(function (cover) {
        if (cover.right <= room.left || cover.left >= room.right) return;
        if (cover.left <= room.left + 1) startCovered = true;
        else limit = Math.min(limit, cover.left);
      });
    }
    if (startCovered || tag.getBoundingClientRect().right > limit - 2) { tag.hidden = true; return; }
    var stayKey = bar.getAttribute("data-stay");
    if (placed[stayKey]) return;
    // Up to its own end a bar keeps its padding; up to a period drawn over it, a small gap.
    var padding = limit < room.right ? 3 : (parseFloat(getComputedStyle(bar).paddingRight) || 0);
    var labels = bar.labels || [];
    for (var j = 0; j < labels.length; j++) {
      text.textContent = labels[j];
      if (text.getBoundingClientRect().right <= limit - padding) { placed[stayKey] = true; break; }
      text.textContent = "";
    }
  }

  function calendar() {
    var props = readable();
    var section = el("section", { class: "card calendar" });
    var key = "past-months";
    append(section, el("div", { class: "section-head" },
      el("h2", { text: "Calendario" }),
      el("button", {
        class: "btn quiet", type: "button", "data-key": key, "aria-pressed": String(state.showPast),
        text: state.showPast ? "Nascondi i mesi passati" : "Mostra i mesi passati",
        onclick: function () { state.showPast = !state.showPast; render(key); }
      })));
    if (!props.length) {
      append(section, el("p", { class: "empty", text: "Nessun calendario da mostrare." }));
      return section;
    }
    var today = L.parts(state.today);
    var to = Math.max.apply(null, props.map(function (prop) { return prop.to; }));
    var from = state.showPast ? Math.min.apply(null, props.map(function (prop) { return prop.from; }))
      : L.dayOf(today.y, today.m, 1);
    var runs = {};
    props.forEach(function (prop) {
      runs[prop.id] = L.familyRuns(L.entriesOf(state.periods, prop.id), prop).filter(function (run) {
        return run.to > from && run.from < to;
      });
    });
    append(section, calendarKey(props[0], runs[props[0].id]));
    append(section, el("p", { class: "hint tap", text: state.store
      ? "Tocca un giorno per dettagli o nuove date."
      : "Tocca un giorno per i dettagli." }));
    var months = L.monthsBetween(from, to);
    var focusDay = state.today >= from && state.today < to ? state.today : from;
    var grid = el("div", { class: "months" + (props.length === 1 ? " single" : "") },
      months.map(function (month) { return monthBlock(month, props, focusDay, runs); }));
    var laneHeight = props.length === 1 ? 26 : 20;
    grid.style.setProperty("--lane-h", laneHeight + "px");
    grid.style.setProperty("--lanes-h", (props.length * laneHeight + (props.length - 1) * GAP) + "px");

    attachTips(grid, ".day", function (node) { return dayTip(Number(node.getAttribute("data-day")), props); }, false);
    grid.addEventListener("click", function (event) {
      var node = event.target.closest ? event.target.closest(".day") : null;
      if (node) daySheet(Number(node.getAttribute("data-day")), props);
    });
    grid.addEventListener("keydown", function (event) {
      var step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
      var current = event.target.closest ? event.target.closest(".day") : null;
      if (!step || !current) return;
      var next = grid.querySelector('.day[data-day="' + (Number(current.getAttribute("data-day")) + step) + '"]');
      if (!next) return;
      event.preventDefault();
      current.tabIndex = -1;
      next.tabIndex = 0;
      next.focus();
    });
    append(section, grid);
    return section;
  }

  /* ---------- owner area ---------- */

  function tile(label, value, note) {
    return el("div", { class: "tile" }, el("div", { class: "label", text: label }),
      el("div", { class: "value", text: value }), note ? el("div", { class: "note", text: note }) : null);
  }

  function netChart(year, series) {
    var peak = 0;
    series.forEach(function (s) {
      s.rows.forEach(function (row) { if (row.net_cents > peak) peak = row.net_cents; });
    });
    if (peak <= 0) return null;
    var scale = L.axisScale(peak);
    var yaxis = el("div", { class: "yaxis", "aria-hidden": "true" }, scale.ticks.map(function (tick) {
      var mark = el("span", { text: F.money0.format(tick / 100) });
      mark.style.bottom = (tick / scale.max * 100) + "%";
      return mark;
    }));
    var area = el("div", { class: "area" }, scale.ticks.slice(1).map(function (tick) {
      var line = el("i", { class: "gridline" });
      line.style.bottom = (tick / scale.max * 100) + "%";
      return line;
    }));
    var groups = el("div", { class: "groups" });
    for (var m = 1; m <= 12; m++) {
      (function (month) {
        var monthName = F.monthName.format(dateOf(L.dayOf(year, month, 1)));
        var spoken = monthName + " " + year + ". " + series.map(function (s) {
          return s.prop.label + ": " + euro(s.rows[month - 1].net_cents);
        }).join(". ") + ".";
        var group = el("button", { class: "group", type: "button", "data-month": String(month), "aria-label": spoken },
          series.map(function (s) {
            var value = s.rows[month - 1].net_cents;
            if (!(value > 0)) return null;
            var column = el("i", { class: "col p" + s.prop.index });
            column.style.height = (value / scale.max * 100) + "%";
            return column;
          }));
        groups.appendChild(group);
      })(m);
    }
    area.appendChild(groups);
    attachTips(groups, ".group", function (node) {
      var month = Number(node.getAttribute("data-month"));
      return [el("div", { class: "tip-title", text: F.month.format(dateOf(L.dayOf(year, month, 1))) })].concat(
        series.map(function (s) {
          return el("div", { class: "tip-row p" + s.prop.index }, el("i", { class: "dash" }),
            el("span", null, el("span", { class: "val", text: euro(s.rows[month - 1].net_cents) }),
              el("span", { class: "who", text: " · " + s.prop.label })));
        }));
    });
    var months = [];
    for (var n = 1; n <= 12; n++) months.push(el("span", { text: F.monthShort.format(dateOf(L.dayOf(year, n, 1))).replace(".", "") }));
    return el("figure", { class: "chart" },
      el("figcaption", { text: "Netto proprietario per mese · " + year }),
      series.length > 1 ? seriesLegend(series.map(function (s) { return s.prop; })) : null,
      el("div", { class: "plot" }, yaxis, area, el("div", { class: "xaxis", "aria-hidden": "true" }, months)));
  }

  /** Keep the full label available to assistive technology even on small screens. */
  function kpiLabel(full, short) {
    if (!short || short === full) return full;
    return [
      el("span", { class: "kpi-full", text: full }),
      el("abbr", { class: "kpi-short", title: full, "aria-label": full, text: short })
    ];
  }

  function kpiHeading(name) {
    if (/^imposta$/i.test(name)) return "Imp.";
    if (/^proprietario$/i.test(name)) return "Prop.";
    if (/^addebiti al proprietario$/i.test(name)) return "Add.";
    return name;
  }

  /** Monthly statistics of one house, with the columns its manager's portal publishes. */
  function kpiTable(year, entry) {
    var names = entry.owner.kpi_columns || [];
    var adrAt = L.roleIndex(entry.owner.kpi_roles, "adr"), netAt = L.roleIndex(entry.owner.kpi_roles, "net");
    var withGross = adrAt !== null;            // gross can be rebuilt as nights x ADR...
    var withRatio = withGross && netAt !== null; // ...and compared with the owner's net
    var headings = ["Mese", "Notti", "Occ."];
    names.forEach(function (name, i) {
      headings.push(kpiLabel(name, i === netAt ? "Netto" : i === adrAt ? "ADR" : kpiHeading(name)));
      if (i === adrAt) headings.push("Lordo");
    });
    if (withRatio) headings.push(kpiLabel("Netto\u00a0su lordo", "Netto %"));

    function line(label, row, className) {
      var values = [F.int.format(row.nights), pct(row.occupancy)];
      row.vals.forEach(function (value, i) {
        values.push(whole(value));
        if (i === adrAt) values.push(whole(row.gross_cents));
      });
      if (withRatio) values.push(pct(row.gross_cents && row.net_cents !== null ? row.net_cents / row.gross_cents : null));
      return el("tr", { class: className }, el("td", null, label), values.map(function (value) {
        return el("td", { class: "num", text: value });
      }));
    }
    var table = el("table", { class: "rows kpi" },
      el("thead", null, el("tr", null, headings.map(function (label, i) {
        return el("th", { scope: "col", class: i ? "num" : null }, label);
      }))),
      el("tbody", null, entry.rows.map(function (row) {
        var month = capital(F.monthName.format(dateOf(L.dayOf(year, row.m, 1))));
        return line(kpiLabel(month, month.slice(0, 3)), row, row.nights ? null : "zero");
      })),
      el("tfoot", null, line(kpiLabel("Totale " + year, "TOT"), entry.house)));
    return [
      el("h4", { text: "Statistiche mensili" }),
      el("div", { class: "scroll" }, table),
      el("p", { class: "hint", text: "Importi arrotondati all’euro." })
    ];
  }

  /** The figures of the house on show, and the nights still to be blocked for the family. */
  function ownerSection() {
    if (!state.owner) return null; // the figures did not open: the calendar is shown without them
    var section = el("section", { class: "card" });
    var byId = {};
    state.owner.properties.forEach(function (raw) { byId[raw.id] = raw; });
    var scoped = readable().filter(function (prop) { return byId[prop.id] && !byId[prop.id].missing; });
    var years = L.kpiYears(scoped.map(function (prop) { return byId[prop.id]; }));
    var current = L.parts(state.today).y;
    if (years.indexOf(state.year) < 0) state.year = years.indexOf(current) >= 0 ? current : years[years.length - 1];
    var year = state.year;

    append(section, el("div", { class: "section-head" },
      el("h2", { text: "Area proprietà" }),
      years.length > 1 ? segmented("year", "Anno", years.map(function (y) { return { id: y, label: String(y) }; }), year,
        function (id, key) { state.year = id; render(key); }) : null));
    append(section, closingList(scoped));
    if (!years.length) {
      append(section, el("p", { class: "empty", text: "Nessun dato economico disponibile per questa casa." }));
      return section;
    }
    var series = scoped.map(function (prop) {
      var house = L.houseYear(byId[prop.id], year);
      return { prop: prop, owner: byId[prop.id], house: house, rows: house.rows };
    });
    var total = L.combine(series.map(function (entry) { return entry.house; }), year);
    var scope = series.length > 1 ? "Totale di " + series.length + " case" : series[0].prop.label;
    append(section, [
      el("p", { class: "hint", text: scope + " · anno " + year }),
      el("div", { class: "tiles" },
        tile("Netto proprietario", euro(total.net_cents)),
        tile("Ricavo lordo", euro(total.gross_cents)),
        tile("Netto su lordo", pct(total.net_ratio)),
        tile("Notti vendute", F.int.format(total.nights)),
        tile("Occupazione", pct(total.occupancy)),
        tile("ADR medio", euro(total.adr_cents))),
      netChart(year, series),
      el("div", { class: "kpi-tables" }, series.map(function (entry) {
        return el("div", { class: "p" + entry.prop.index },
          el("h3", null, el("i", { class: "swatch" }), entry.prop.label),
          kpiTable(year, entry));
      }))
    ]);
    return section;
  }

  /* ---------- profit and loss ---------- */

  function missing(value) { return value === null || value === undefined; }
  function amount(cents) { return missing(cents) ? "–" : F.amount.format(cents / 100); }
  function pct1(ratio) { return missing(ratio) ? "–" : F.pct1.format(ratio); }
  function nightsCount(count) { return missing(count) ? "–" : F.int.format(count); }
  /**
   * A year of a house is read in euros, not in cents: here amounts are rounded to the
   * euro (halves away from zero, and never "-0"). The cents stay in the houses' own
   * tables and in the tooltips of the chart.
   */
  function wholeEuros(cents) {
    var value = Math.round(Math.abs(cents) / 100);
    return cents < 0 && value ? -value : value;
  }
  function whole(cents) { return missing(cents) ? "–" : F.int.format(wholeEuros(cents)); }
  function euro0(cents) { return missing(cents) ? "–" : F.money0.format(wholeEuros(cents)); }

  /**
   * The statement: income, costs and result, a column per house and one for all of them.
   * Amounts are plain numbers in whole euros; the unit is said once, above.
   */
  function pnlTable(props, result) {
    var columns = result.houses.concat(props.length > 1 ? [result.total] : []);
    var width = columns.length + 1;
    /** One part of the statement: its own group of rows, under a heading that names it. */
    function part(text, rows) {
      return el("tbody", null,
        el("tr", { class: "part" }, el("th", { colspan: String(width), scope: "rowgroup", text: text })), rows);
    }
    function row(label, sub, cells, strong) {
      return el("tr", { class: strong ? "sum" : null },
        el("th", { scope: "row" }, label, sub ? el("span", { class: "sub", text: sub }) : null),
        cells.map(function (cell) {
          return el("td", { class: "num" }, cell.text, cell.sub ? el("span", { class: "sub", text: cell.sub }) : null);
        }));
    }
    function each(format, field) {
      return columns.map(function (column) { return { text: format(column[field]) }; });
    }
    var income = [
      row("ADR medio", "per notte", each(amount, "adr_cents")), // a price: to the cent
      row("Notti vendute", null, each(nightsCount, "nights")),
      row("Ricavi lordi", null, each(whole, "gross_cents")),
      // What stays with the manager, the channels and the tax office, and its share of the gross.
      row("Trattenute", "Tasse + Gestione Agenzia", columns.map(function (column) {
        return { text: whole(column.withheld_cents), sub: column.withheld_ratio === null ? null : pct(column.withheld_ratio) };
      })),
      row("Ricavi netti", null, each(whole, "net_cents"), true)
    ];
    var costs = result.lines.map(function (line) {
      var cells = line.amounts.map(function (value) { return { text: value === null ? "n.a." : whole(value) }; });
      if (props.length > 1) cells.push({ text: whole(line.total) });
      return row(line.label, null, cells);
    });
    costs.push(row("Totale spese", null, each(whole, "costs_cents"), true));
    var outcome = [
      row("Margine", "ricavi netti − spese", each(whole, "margin_cents"), true),
      row("Margine %", "sul ricavo netto", each(pct1, "margin_ratio")),
      // At this year's net per night, how many nights pay the year's costs.
      row("Notti di pareggio", "per coprire le spese", each(nightsCount, "breakeven_nights"))
    ];
    var table = el("table", { class: "rows kpi statement" },
      el("thead", null, el("tr", null,
        el("th", { scope: "col", text: "Voce" }),
        props.map(function (prop) {
          // A long name wraps under its first word, which stays beside the swatch.
          var cut = prop.label.indexOf(" ");
          return el("th", { scope: "col", class: "num p" + prop.index },
            el("span", { class: "keep" }, el("i", { class: "swatch" }), cut < 0 ? prop.label : prop.label.slice(0, cut)),
            cut < 0 ? null : prop.label.slice(cut));
        }),
        props.length > 1 ? el("th", { scope: "col", class: "num", text: "Totale" }) : null)),
      part("Entrate", income), part("Spese", costs), part("Risultato", outcome));
    return el("div", { class: "scroll" }, table);
  }

  /**
   * Where the costs go: one bar per cost, the largest first, split by house. The bars
   * rank the costs; the figures are beside them and, house by house, in the statement.
   */
  function costBars(props, result, year) {
    var lines = result.lines.filter(function (line) { return line.total > 0; })
      .sort(function (a, b) { return b.total - a.total; });
    if (!lines.length) return null;
    var most = lines[0].total, all = result.total.costs_cents;
    var list = el("div", { class: "costs" }, lines.map(function (line, index) {
      var share = all > 0 ? line.total / all : null;
      var spoken = line.label + ": " + euro(line.total) + (share === null ? "" : ", " + pct(share) + " delle spese") + ". " +
        props.map(function (prop, i) {
          return prop.label + ": " + (line.amounts[i] === null ? "non applicabile" : euro(line.amounts[i]));
        }).join(". ") + "." + (line.note ? " Nota: " + line.note + "." : "");
      var track = el("span", { class: "track", "aria-hidden": "true" }, props.map(function (prop, i) {
        var value = line.amounts[i];
        if (!(value > 0)) return null;
        var segment = el("i", { class: "seg-bar p" + prop.index });
        segment.style.width = (value / most * 100) + "%";
        return segment;
      }));
      return el("button", { class: "cost", type: "button", "data-line": String(index), "aria-label": spoken },
        el("span", { class: "cost-name" }, line.label, line.note ? el("span", { class: "sub", text: line.note }) : null),
        el("span", { class: "cost-value" }, euro0(line.total),
          share === null ? null : el("span", { class: "sub", text: pct(share) })),
        track);
    }));
    attachTips(list, ".cost", function (node) {
      var line = lines[Number(node.getAttribute("data-line"))];
      return [el("div", { class: "tip-title", text: line.label })].concat(props.map(function (prop, i) {
        return el("div", { class: "tip-row p" + prop.index }, el("i", { class: "dash" }),
          el("span", null, el("span", { class: "val", text: line.amounts[i] === null ? "n.a." : euro(line.amounts[i]) }),
            el("span", { class: "who", text: " · " + prop.label })));
      }), line.note ? el("div", { class: "tip-note", text: line.note }) : null);
    });
    return el("figure", { class: "chart" },
      el("figcaption", { text: "Dove vanno le spese · " + year }),
      props.length > 1 ? seriesLegend(props) : null,
      list);
  }

  /** "2026", "2026 e 2027", "2026, 2027 e 2028". */
  /** The year's profit and loss of the houses: what came in, what they cost, what is left. */
  function pnlSection() {
    var byId = {};
    state.owner.properties.forEach(function (raw) { byId[raw.id] = raw; });
    var props = state.props.filter(function (prop) { return !prop.missing && byId[prop.id] && !byId[prop.id].missing; });
    // A year's income is known only while the portals are read for it (see coveredYears).
    var readFor = L.coveredYears(props);
    // Every year the portals are read for can be chosen: one the workbook has no sheet for
    // yet is set against the costs of the latest sheet before it (see L.sheetFor).
    var written = pnlSheets();
    var years = written.length ? readFor : [];
    var current = L.parts(state.today).y;
    if (years.indexOf(state.pnlYear) < 0) state.pnlYear = years.indexOf(current) >= 0 ? current : years[years.length - 1];
    var year = state.pnlYear;
    var sheet = years.length ? L.sheetFor(written, year) : null;
    var chooser = null;
    if (years.length > 1) {
      chooser = el("select", {
        class: "input year", id: "pnl-year", "data-key": "pnl-year", "aria-label": "Anno",
        onchange: function () { state.pnlYear = Number(chooser.value); render("pnl-year"); }
      }, years.map(function (y) {
        var option = el("option", { value: String(y), text: String(y) });
        option.selected = y === year;
        return option;
      }));
    }
    var section = el("section", { class: "card pnl" },
      el("div", { class: "section-head" }, el("h2", { text: "P&L · conto economico" }), chooser));
    if (!props.length) {
      append(section, el("p", { class: "empty", text: "Nessun dato dei portali disponibile: il conto economico non si può calcolare." }));
      return section;
    }
    if (!sheet) {
      append(section, el("p", { class: "empty",
        text: "I dati dei portali non coprono un anno intero: il conto economico non si può calcolare." }));
      return section;
    }
    var result = L.profitAndLoss(props.map(function (prop) { return byId[prop.id]; }), sheet, year);
    var total = result.total;
    var revised = "";
    if (typeof sheet.updated === "string" && /^\d{4}-\d{2}-\d{2}$/.test(sheet.updated)) {
      revised = " · aggiornate il " + F.shortYear.format(dateOf(L.dayFromYmd(sheet.updated)));
    }
    // A house whose portal could not be read has no income to show: it is left out, and said.
    var left = state.props.filter(function (prop) { return props.indexOf(prop) < 0; })
      .map(function (prop) { return prop.label; });
    append(section, [
      // The income of a year still running is what is booked so far; the costs are the whole year's.
      el("p", { class: "hint", text: "Prenotazioni ricevute per il " + year + " · Spese annue" +
        (sheet.year === year ? "" : " dal foglio " + sheet.year + " (manca il " + year + ")") + revised }),
      left.length ? el("p", { class: "hint left-out" }, icon("unknown"),
        el("span", { text: (left.length === 1 ? "Non compresa: " : "Non comprese: ") + left.join(", ") +
          " (dati del portale non disponibili)." })) : null,
      el("div", { class: "tiles" },
        tile("Ricavi netti", euro0(total.net_cents), props.length > 1 ? "delle " + props.length + " case" : null),
        tile("Spese annue", euro0(total.costs_cents)),
        tile("Margine", euro0(total.margin_cents), "ricavi netti − spese"),
        tile("Margine %", pct1(total.margin_ratio), "sul ricavo netto"),
        tile("Notti di pareggio", nightsCount(total.breakeven_nights), "vendute: " + F.int.format(total.nights))),
      pnlTable(props, result),
      // Each figure is rounded on its own, as in any statement kept in whole euros.
      el("p", { class: "hint rounding", text: "Importi arrotondati all’euro." }),
      costBars(props, result, year)
    ]);
    return section;
  }

  /* ---------- the house rules ---------- */

  /** A paragraph's words, with what the document makes bold, italic or underlined. */
  function ruleSpans(spans) {
    return L.conciseRule(spans).map(function (span) {
      var node = document.createTextNode(span.t);
      if (span && span.u) node = el("span", { class: "u" }, node);
      if (span && span.i) node = el("em", null, node);
      if (span && span.b) node = el("strong", null, node);
      return node;
    });
  }

  /** The rules the family agreed on, as the first page of the owner's document has them. */
  function rulesSection() {
    var blocks = ruleBlocks();
    var section = el("section", { class: "card rules" });
    var head = el("div", { class: "rules-head" });
    var list = null;
    var titled = false;
    append(section, head);
    blocks.forEach(function (block) {
      if (block.kind === "title" && !titled) {
        titled = true;
        append(head, el("h2", null, ruleSpans(block.spans)));
      } else if (block.kind === "subtitle" || block.kind === "title") {
        append(head, el("p", { class: "subtitle" }, ruleSpans(block.spans)));
      } else if (block.kind === "item") {
        if (!list) { list = el("ol", { class: "rule-list" }); append(section, list); }
        var item = el("li", null,
          el("span", { class: "rule-n", "aria-hidden": "true", text: typeof block.n === "number" ? block.n + "." : "•" }),
          el("p", null, ruleSpans(block.spans)));
        if (typeof block.n === "number") item.setAttribute("value", String(block.n));
        append(list, item);
      } else {
        list = null; // a paragraph between the rules ends the list it follows
        append(section, el("p", { class: "rule-text" }, ruleSpans(block.spans)));
      }
    });
    if (!titled) append(head, el("h2", { text: "Regole" }));
    return section;
  }

  /** Use plain links: no player or remote thumbnail loads when the page is opened. */
  function videosSection() {
    return el("section", { class: "card videos" },
      el("div", { class: "section-head" }, el("h2", { text: "Video di istruzioni" })),
      el("div", { class: "video-groups" }, state.videoGroups.map(function (group) {
        return el("section", { class: "video-house p" + group.prop.index },
          el("div", { class: "house-head" }, el("i", { class: "swatch", "aria-hidden": "true" }),
            el("h3", { text: group.prop.label }), el("span", { class: "hint", text: group.items.length + " video" })),
          el("ul", null, group.items.map(function (item) {
            return el("li", null, el("a", {
              href: "https://www.youtube.com/watch?v=" + item.id,
              target: "_blank", rel: "noopener noreferrer",
              "aria-label": item.title + " · " + group.prop.label + " (YouTube, nuova scheda)"
            }, icon("play"), el("span", { text: item.title }), icon("external")));
          })));
      })));
  }

  function footer() {
    return el("footer", { class: "foot" },
      el("p", { text: "Le date libere restano prenotabili. Quelle bloccate sono chiuse alla vendita e senza ospiti." }),
      state.family.note ? el("p", { text: state.family.note }) : null);
  }

  function render(focusKey) {
    var scroll = window.scrollY;
    state.periods = L.withOwnerBlocks(state.entries, state.props, state.groups);
    hideTip();
    clear(root);
    if (state.extra === PNL && !pnlSheets().length) state.extra = null;
    if (state.extra === RULES && !ruleBlocks().length) state.extra = null;
    root.appendChild(el("div", { class: "shell" }, header(), banners(), houseTabs(),
      state.extra === PNL ? pnlSection()
        : state.extra === RULES ? rulesSection()
          : state.extra === VIDEOS ? videosSection()
            : [controlPanel(), availability(), calendar(), familySection(), ownerSection(), footer()]));
    window.scrollTo(0, scroll);
    fitLabels();
    // Not while a sheet is open: the focus belongs inside it, and it will ask for it back.
    if (!sheet) focusByKey(focusKey);
  }

  /** Give the focus to the control with this key in the page as it is drawn now. */
  function focusByKey(key) {
    if (!key) return;
    var marked = root.querySelectorAll("[data-key]");
    for (var i = 0; i < marked.length; i++) {
      var node = marked[i];
      if (node.getAttribute("data-key") !== key) continue;
      if (node.classList.contains("day")) { // the calendar is one tab stop: move it here
        var stop = root.querySelector('.months .day[tabindex="0"]');
        if (stop) stop.tabIndex = -1;
        node.tabIndex = 0;
      }
      node.focus({ preventScroll: true });
      return;
    }
  }

  /* ---------- start ---------- */

  function boot() {
    state = blankState();
    var keys = loadKeys();
    if (!keys || keys.salt !== envelope.kdf.salt || !keys.family) {
      if (keys) clearKeys();
      renderLock();
      return;
    }
    function changed() {
      clearKeys();
      renderLock("La password è cambiata: inseriscila di nuovo.");
    }
    // A key remembered for the figures alone, from when they had their own password, opens
    // nothing any more: it is not kept.
    if (keys.owner) saveKeys({ salt: keys.salt, family: keys.family });
    C.unlock(envelope, C.b64ToBytes(keys.family)).then(function (opened) {
      if (opened) enter(opened, true); else changed();
    }).catch(changed);
  }

  boot();

  // Keep a copy of the page for when there is no connection (see sw.js). Only where the
  // browser allows it: over https, or on the machine the page is being tried on.
  if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
    navigator.serviceWorker.register("sw.js").catch(function () { /* the page works without it */ });
  }
})();
