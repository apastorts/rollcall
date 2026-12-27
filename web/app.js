"use strict";

const TYPES = {
  "router": ["Router", "router"], "access-point": ["Access point", "wifi"],
  "computer": ["Computer", "monitor"], "laptop": ["Laptop", "laptop"], "server": ["Server", "server"], "nas": ["Network storage", "hard-drive"],
  "phone": ["Phone", "smartphone"], "tablet": ["Tablet", "tablet"], "watch": ["Watch", "watch"],
  "tv": ["TV or streaming box", "tv"], "speaker": ["Speaker", "speaker"], "console": ["Games console", "gamepad-2"],
  "camera": ["Camera", "cctv"], "printer": ["Printer", "printer"],
  "light": ["Light", "lightbulb"], "plug": ["Smart plug", "plug"], "hub": ["Smart home hub", "house"], "iot": ["Smart device", "cpu"], "voip": ["Desk phone", "phone"],
  "unknown": ["Unidentified", "circle-question-mark"],
};
const GROUPS = [["network", "Network"], ["computers", "Computers"], ["phones", "Phones"], ["media", "TV and audio"],
  ["home", "Smart home"], ["cameras", "Cameras"], ["printers", "Printers"], ["unknown", "Unidentified"]];
const ANNOUNCES = {
  "_airplay": "AirPlay", "_raop": "AirPlay audio", "_googlecast": "Google Cast", "_spotify-connect": "Spotify Connect", "_sonos": "Sonos",
  "_ipp": "Printing", "_ipps": "Secure printing", "_printer": "Printing", "_pdl-datastream": "Printing", "_hap": "Apple Home", "_homekit": "Apple Home",
  "_companion-link": "Apple device link", "_apple-mobdev2": "iPhone or iPad sync", "_smb": "File sharing", "_afpovertcp": "File sharing", "_ssh": "Remote login",
  "_sftp-ssh": "File transfer", "_workstation": "Workstation", "_http": "Web page", "_rfb": "Screen sharing", "_androidtvremote2": "Android TV remote",
  "_amzn-wplay": "Fire TV", "_hue": "Philips Hue", "_esphomelib": "ESPHome", "_shelly": "Shelly", "_matter": "Matter", "_home-assistant": "Home Assistant",
  "_plexmediasvr": "Plex", "_device-info": "Device information", "_nut": "UPS monitor", "_axis-video": "Axis camera",
};
const WEB_PORTS = new Set([80, 81, 443, 3000, 3001, 5000, 5001, 8000, 8006, 8008, 8069, 8080, 8081, 8096, 8123, 8200, 8443, 8888, 9000, 9001, 9090, 9443, 32400]);

const $ = (id) => document.getElementById(id);
const still = matchMedia("(prefers-reduced-motion: reduce)");
const narrow = matchMedia("(max-width: 56rem)");
const devices = new Map();
const rows = new Map();
let cells = [], net = null, cidr = null, block = 0, scanning = null, lastScan = null, networks = [];
let phone = false, demo = false, waiting = null; // waiting: scan this once the running scan ends
let filter = "all", term = "", sortBy = "ip", picked = null, editing = false, phase = "", returnTo = null;

/* ---------- small helpers */
function el(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) node.append(kid);
  return node;
}
function icon(name) {
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), use = document.createElementNS(ns, "use");
  svg.setAttribute("class", "i"); svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "icons.svg#" + name); svg.append(use);
  return svg;
}
const typeOf = (d) => TYPES[d.type] || TYPES.unknown;
const nameOf = (d) => d.name || (d.is_gateway ? "Router" : d.vendor ? d.vendor + " device" : "Unnamed device");
const num = (ip) => ip.split(".").reduce((n, p) => n * 256 + +p, 0);
const dotted = (n) => [24, 16, 8, 0].map((s) => Math.floor(n / 2 ** s) % 256).join(".");
const latency = (ms) => ms === null || ms === undefined ? "" : ms < 10 ? ms.toFixed(1) + " ms" : Math.round(ms) + " ms";
function ago(t) {
  const s = Date.now() / 1000 - t, r = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  if (s < 60) return "just now";
  if (s < 3600) return r.format(-Math.round(s / 60), "minute");
  if (s < 86400) return r.format(-Math.round(s / 3600), "hour");
  return r.format(-Math.round(s / 86400), "day");
}
const when = (t) => new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
async function post(url, body) {
  const res = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-Rollcall": "1" }, body: JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok && res.status !== 409) throw new Error(data.error || "Rollcall did not accept that. Try again.");
  return data;
}
let toastTimer;
function toast(text) {
  $("toast").textContent = text; $("toast").classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").classList.remove("show"), 2200);
}
function alertText(text) { $("alert").textContent = text || ""; $("alert").hidden = !text; }

/* ---------- the board */
function buildBoard() {
  const here = networks.find((n) => n.cidr === cidr), first = num(here.first), last = num(here.last);
  net = { first, last, base: first - first % 256, subnet: cidr.includes("/") }; // base starts the first block of 256
  const count = Math.ceil((last + 1 - net.base) / 256);
  block = Math.min(block, count - 1);
  $("blocks").hidden = count < 2;
  $("blocks").replaceChildren(...(count < 2 ? [] : Array.from({ length: count }, (_, i) => el("button", {
    type: "button", "aria-pressed": String(i === block), onclick: () => { block = i; buildBoard(); draw(); },
  }, dotted(net.base + i * 256).replace(/\.\d+$/, ".x")))));
  const start = Math.max(first, net.base + block * 256), end = Math.min(last, net.base + block * 256 + 255);
  cells = Array.from({ length: end - start + 1 }, (_, i) => {
    const n = start + i;
    const node = el("div", { class: lastScan ? "cell swept" : "cell" }, String(n % 256));
    node.dataset.ip = dotted(n);
    return node;
  });
  $("board").replaceChildren(...cells);
}
function cellFor(ip) {
  const i = num(ip) - Math.max(net.first, net.base + block * 256);
  return cells[i] || null;
}
const byIp = (ip) => {
  let hit = null;
  for (const d of devices.values()) if (d.ip === ip && (!hit || d.online)) hit = d;
  return hit;
};
function paintCell(cell, d) {
  const state = d ? [d.type, d.group, d.online].join() : "";
  if (cell.dataset.state !== state) {
    const wasOn = cell.classList.contains("on");
    cell.dataset.state = state;
    cell.classList.toggle("on", !!d); cell.classList.toggle("off", !!d && !d.online);
    if (d) {
      cell.style.setProperty("--c", `var(--${d.group})`);
      cell.replaceChildren(icon(typeOf(d)[1]));
      if (!wasOn && scanning) {
        cell.classList.remove("calling"); cell.classList.add("land", "ping");
        setTimeout(() => cell.classList.remove("land", "ping"), 900);
      }
    } else {
      cell.style.removeProperty("--c");
      cell.textContent = cell.dataset.ip.split(".")[3];
    }
  }
  cell.classList.toggle("dim", !!d && !matches(d));
  cell.classList.toggle("picked", !!d && d.key === picked);
}
function sweep(from, to) {
  for (let n = num(from); n <= num(to); n++) {
    const cell = cellFor(dotted(n));
    if (!cell) continue;
    cell.classList.add("calling");
    setTimeout(() => { cell.classList.remove("calling"); cell.classList.add("swept"); }, 170);
  }
}
$("board").addEventListener("click", (e) => {
  const cell = e.target.closest(".cell"), d = cell && byIp(cell.dataset.ip);
  if (d) select(d.key, cell);
});
$("board").addEventListener("pointerover", (e) => {
  const cell = e.target.closest(".cell"); if (!cell) return;
  const d = byIp(cell.dataset.ip), n = num(cell.dataset.ip);
  $("pointer").textContent = d ? `${nameOf(d)}, ${d.ip}${d.online ? "" : ", offline"}`
    : `${cell.dataset.ip}: ` + (net.subnet && (n === net.first || n === net.last) ? "reserved" : "no answer");
});
$("board").addEventListener("pointerleave", () => { $("pointer").textContent = ""; });

/* ---------- list */
function matches(d) {
  if (filter === "offline" ? d.online : filter === "new" ? !d.is_new : filter !== "all" && d.group !== filter) return false;
  if (!term) return true;
  const text = [nameOf(d), d.ip, d.mac, d.vendor, d.maker, d.model, d.hostname, typeOf(d)[0],
    ...d.ports.flatMap((p) => [p.port, p.name, p.title])].join(" ").toLowerCase();
  return term.split(/\s+/).every((t) => text.includes(t));
}
const order = {
  ip: (a, b) => num(a.ip) - num(b.ip),
  mac: (a, b) => (a.mac ? 0 : 1) - (b.mac ? 0 : 1) || (a.mac || "").localeCompare(b.mac || "") || order.ip(a, b), // without one: last
  name: (a, b) => nameOf(a).localeCompare(nameOf(b), undefined, { sensitivity: "base" }) || order.ip(a, b),
  group: (a, b) => GROUPS.findIndex((g) => g[0] === a.group) - GROUPS.findIndex((g) => g[0] === b.group) || order.ip(a, b),
  latency: (a, b) => (a.latency ?? 1e9) - (b.latency ?? 1e9) || order.ip(a, b),
  new: (a, b) => b.first_seen - a.first_seen || order.ip(a, b),
};
function makeRow(key) {
  const li = el("li", { class: "row" });
  const button = el("button", { type: "button", "aria-controls": "detail", onclick: () => select(key, li.querySelector(".tag")) });
  li.append(button);
  return li;
}
function fillRow(li, d) {
  const state = JSON.stringify([d.type, d.group, nameOf(d), d.online, d.ip, d.mac, d.vendor, d.maker, d.model, d.latency, d.is_new, d.ports.map((p) => p.port), d.online || ago(d.last_seen)]);
  const button = li.firstChild;
  button.setAttribute("aria-expanded", String(d.key === picked));
  if (li.dataset.state === state) return;
  li.dataset.state = state;
  li.classList.toggle("off", !d.online); li.classList.toggle("nomac", !d.mac);
  li.style.setProperty("--c", `var(--${d.group})`);
  const maker = d.maker || d.vendor;
  button.replaceChildren(
    el("span", { class: "tag" }, icon(typeOf(d)[1])),
    el("span", { class: "who" },
      el("strong", {}, el("span", {}, nameOf(d)), d.is_new && el("em", { class: "new", style: "font-style:normal" }, "New")),
      el("small", {}, [typeOf(d)[0], maker, d.is_self && (phone ? "this phone" : "this computer")].filter(Boolean).join(" · "))),
    el("span", { class: "ip" }, d.ip),
    el("span", { class: "mac" }, d.mac || ""),
    el("span", { class: "svc" }, [...new Set(d.ports.map((p) => p.name))].join(", ")),
    el("span", { class: "when" }, d.online ? latency(d.latency) || "Online" : "Seen " + ago(d.last_seen)),
  );
}
let queued = false;
function draw() {
  if (queued) return;
  queued = true;
  requestAnimationFrame(() => { queued = false; drawNow(); });
}
function drawNow() {
  if (!cidr) return drawEmpty(0);
  const shown = [...devices.values()].filter(matches).sort(order[sortBy]);
  const list = $("list"), before = new Map();
  const animate = !still.matches && !document.hidden;
  if (animate) for (const [key, li] of rows) if (li.isConnected) before.set(key, li.offsetTop);

  const keep = new Set(shown.map((d) => d.key));
  for (const [key, li] of rows) if (!keep.has(key)) { li.remove(); if (!devices.has(key)) rows.delete(key); }
  shown.forEach((d, i) => {
    let li = rows.get(d.key);
    if (!li) rows.set(d.key, li = makeRow(d.key));
    fillRow(li, d);
    if (list.children[i] !== li) list.insertBefore(li, list.children[i] || null);
  });
  if (animate) shown.forEach((d, i) => {
    const li = rows.get(d.key), old = before.get(d.key);
    if (old === undefined) {
      li.animate([{ opacity: 0, clipPath: "inset(0 100% 0 0)" }, { opacity: 1, clipPath: "inset(0 0 0 0)" }],
        { duration: 420, delay: scanning ? 0 : Math.min(i, 12) * 18, easing: "cubic-bezier(.16,1,.3,1)", fill: "backwards" });
    } else if (Math.abs(old - li.offsetTop) > 1 && Math.abs(old - li.offsetTop) < 1500) {
      li.animate([{ transform: `translateY(${old - li.offsetTop}px)` }, { transform: "none" }], { duration: 320, easing: "cubic-bezier(.16,1,.3,1)" });
    }
  });

  const placed = new Map();
  for (const d of devices.values()) if (!placed.has(d.ip) || d.online) placed.set(d.ip, d);
  for (const cell of cells) paintCell(cell, placed.get(cell.dataset.ip));
  drawFilters(); drawSummary(); drawEmpty(shown.length);
}
function drawFilters() {
  const all = [...devices.values()], count = {};
  for (const d of all) count[d.group] = (count[d.group] || 0) + 1;
  const items = [["all", "All", all.length], ...GROUPS.filter(([g]) => count[g]).map(([g, label]) => [g, label, count[g]])];
  const fresh = all.filter((d) => d.is_new).length, off = all.filter((d) => !d.online).length;
  if (fresh) items.push(["new", "New", fresh]);
  if (off) items.push(["offline", "Offline", off]);
  if (!items.some(([id]) => id === filter)) { filter = "all"; draw(); }
  const state = JSON.stringify([items, filter]);
  if ($("filters").dataset.state === state) return;
  const hadFocus = $("filters").contains(document.activeElement) && document.activeElement.dataset.id;
  $("filters").dataset.state = state;
  $("filters").replaceChildren(...items.map(([id, label, n]) => {
    const colour = GROUPS.some(([g]) => g === id);
    const b = el("button", { type: "button", "data-id": id, "aria-pressed": String(filter === id), onclick: () => { filter = id; draw(); } },
      colour && el("i", { class: "dot", style: `--c:var(--${id})` }), `${label} ${n}`);
    return b;
  }));
  if (hadFocus) $("filters").querySelector(`[data-id="${hadFocus}"]`)?.focus();
}
function drawSummary() {
  const all = [...devices.values()], on = all.filter((d) => d.online).length;
  let text;
  const where = networks.find((n) => n.cidr === cidr)?.iface === "added" ? "in this range" : "on your network";
  if (waiting) text = "Another scan is running. This one starts when it finishes.";
  else if (scanning) text = `${phase || "Starting"}. ${on} ${on === 1 ? "device has" : "devices have"} answered.`;
  else if (!lastScan) text = where === "in this range" ? "This range has not been scanned yet." : "This network has not been scanned yet.";
  else text = `${on} ${on === 1 ? "device" : "devices"} ${where}, checked ${ago(lastScan)}.`;
  if ($("summary").textContent !== text) $("summary").textContent = text;
  document.title = on ? `${on} devices, Rollcall` : "Rollcall";
}
function drawEmpty(shown) {
  const box = $("empty");
  box.hidden = shown > 0 || (scanning && !devices.size);
  if (box.hidden) return;
  const text = !cidr && phone ? ["Not on Wi-Fi", "Connect this phone to the Wi-Fi network you want to see. Rollcall never scans mobile data."]
    : !cidr ? ["No network found", "Connect this computer to Wi-Fi or a cable, then reload. In Docker, the container needs host networking. You can also start Rollcall with --subnet 192.168.1.0/24."]
    : devices.size ? ["No devices match", "Clear the search or choose another filter to see the rest."]
      : lastScan ? ["Nothing answered", "No device answered in this range. If it is a different subnet, check that your router allows traffic to it."]
      : ["Nothing here yet", "Scan the network to call every address and list what answers."];
  box.replaceChildren(el("h2", {}, text[0]), el("p", {}, text[1]));
}

/* ---------- details */
function select(key, from) {
  const same = picked === key;
  if (same && !narrow.matches) return close();
  picked = key; editing = false; returnTo = rows.get(key)?.firstChild || null;
  const rect = from?.getBoundingClientRect(), wasOpen = !$("detail").hidden;
  $("detail").hidden = false; $("scrim").hidden = false; $("split").classList.add("open");
  drawDetail(); draw();
  $("detail").scrollTop = 0;
  if (!still.matches) {
    const ease = "cubic-bezier(.16,1,.3,1)";
    if (!wasOpen) $("detail").animate(narrow.matches ? [{ transform: "translateY(100%)" }, { transform: "none" }]
      : [{ clipPath: "inset(0 0 0 100% round 14px)", opacity: 0 }, { clipPath: "inset(-40px -40px -40px -40px round 14px)", opacity: 1 }], { duration: 380, easing: ease });
    const tag = $("detail").querySelector(".tag"), to = tag.getBoundingClientRect();
    if (rect && rect.bottom > 0 && !narrow.matches) tag.animate([
      { transform: `translate(${rect.left - to.left}px, ${rect.top - to.top}px) scale(${rect.width / to.width})`, transformOrigin: "0 0" },
      { transform: "none", transformOrigin: "0 0" }], { duration: 460, easing: ease });
  }
  $("detail").focus({ preventScroll: true });
}
function close() {
  picked = null; editing = false;
  $("detail").hidden = true; $("scrim").hidden = true; $("split").classList.remove("open");
  draw();
  if (returnTo?.isConnected) returnTo.focus({ preventScroll: true });
}
async function copy(text) {
  try {
    const done = navigator.clipboard && await navigator.clipboard.writeText(text).then(() => true, () => false);
    if (!done) { // plain http on another device has no clipboard API
      const t = el("textarea", { style: "position:fixed;opacity:0" }); t.value = text; document.body.append(t); t.select();
      const ok = document.execCommand("copy"); t.remove(); if (!ok) throw 0;
    }
    toast("Copied " + text);
  } catch { toast("Could not copy. Select the text instead."); }
}
function drawDetail() {
  const d = devices.get(picked), box = $("detail");
  if (!d) return close();
  box.style.setProperty("--c", `var(--${d.group})`);
  box.classList.toggle("off", !d.online);
  const web = d.ports.filter((p) => WEB_PORTS.has(p.port) && p.web), main = web.find((p) => p.port === 443) || web.find((p) => p.port === 80) || web[0];
  const link = (p) => `${p.secure ? "https" : "http"}://${d.ip}${p.port === 80 || p.port === 443 ? "" : ":" + p.port}/`;
  const fact = (label, value, note) => value && el("div", {}, el("dt", {}, label), el("dd", {}, value, note && el("small", {}, note)));
  const copyable = (text) => text && el("button", { class: "copy", type: "button", "aria-label": `Copy ${text}`, onclick: () => copy(text) }, el("span", { class: "mono" }, text), icon("copy"));
  const said = [...new Set(d.services.map((s) => ANNOUNCES[s.split(".")[0]]).filter(Boolean))];

  const parts = [
    el("div", { class: "detail-top" }, el("span", { class: "tag" }, icon(typeOf(d)[1])),
      el("div", {}, el("h2", {}, nameOf(d)), el("p", {}, `${typeOf(d)[0]}, ${d.online ? "online" : "offline"}`)),
      el("button", { class: "quiet", type: "button", "aria-label": "Close details", onclick: close }, icon("x"))),
  ];
  if (editing) {
    const name = el("input", { maxlength: 60, placeholder: d.found_name || d.hostname || "Kitchen TV" }); name.value = d.custom_name;
    const type = el("select", {}, el("option", { value: "" }, "Detect automatically"),
      Object.entries(TYPES).filter(([k]) => k !== "unknown").map(([k, [label]]) => el("option", { value: k }, label)));
    type.value = d.custom_type;
    const save = el("button", { class: "btn main" }, "Save");
    parts.push(el("form", { class: "edit", onsubmit: async (e) => {
      e.preventDefault(); save.disabled = true;
      try {
        const saved = await post("/api/device", { key: d.key, name: name.value, type: type.value });
        devices.set(saved.key, saved); editing = false; drawDetail(); draw(); toast("Saved"); box.focus({ preventScroll: true });
      } catch (err) { save.disabled = false; toast(err.message); }
    } }, el("label", {}, "Name", name), el("label", {}, "Kind of device", type),
    el("div", { class: "acts", style: "margin-top:0" }, save, el("button", { class: "btn", type: "button", onclick: () => { editing = false; drawDetail(); } }, "Cancel"))));
  } else {
    let sure = false;
    parts.push(el("div", { class: "acts" },
      main && d.online && el("a", { class: "btn main", href: link(main), target: "_blank", rel: "noreferrer noopener" }, icon("external-link"), "Open its web page"),
      el("button", { class: "btn", type: "button", onclick: () => { editing = true; drawDetail(); box.querySelector("input").focus(); } }, icon("pencil"), "Rename"),
      !d.online && el("button", { class: "btn bad", type: "button", onclick: async (e) => {
        if (!sure) { sure = true; e.currentTarget.lastChild.textContent = "Remove for good?"; return; }
        try { await post("/api/forget", { key: d.key }); devices.delete(d.key); close(); toast("Removed"); } catch (err) { toast(err.message); }
      } }, icon("trash-2"), "Remove")));
  }
  parts.push(el("dl", { class: "facts" },
    fact("IP address", copyable(d.ip), d.is_gateway ? "Your network's gateway" : d.is_self ? (phone ? "This phone" : "This computer") : null),
    fact("MAC address", copyable(d.mac), d.private_mac && "Randomised by the device for privacy, so its maker is hidden"),
    fact("Maker", d.maker || d.vendor, d.maker && d.vendor && !d.vendor.toLowerCase().includes(d.maker.toLowerCase().split(" ")[0]) && `Network chip by ${d.vendor}`),
    fact("Model", d.model), fact("Hostname", d.hostname && el("span", { class: "mono" }, d.hostname)), fact("Workgroup", d.workgroup),
    fact("Reply time", latency(d.latency)), fact("First seen", when(d.first_seen)), fact("Last seen", when(d.last_seen))));

  if (!phone && !d.mac) parts.push(el("p", { class: "note", style: "margin-top:.75rem" }, "Its MAC address is not known. Routers hide MAC addresses from other subnets, so they only show for the network you are connected to."));
  if (phone && !d.mac && !demo) parts.push(el("p", { class: "note", style: "margin-top:.75rem" }, "Phones keep MAC addresses from apps, so the maker shows only when the device says it. Use Rollcall on a computer to see both."));
  parts.push(el("h3", {}, "Open services"));
  parts.push(d.ports.length ? el("ul", { class: "ports" }, d.ports.map((p) => el("li", {},
    el("span", { class: "no" }, String(p.port)),
    el("span", {}, p.name, (p.title || p.server || p.banner) && el("small", {}, [p.title, p.server, p.banner].filter(Boolean).join(" · "))),
    p.web && WEB_PORTS.has(p.port) && el("a", { href: link(p), target: "_blank", rel: "noreferrer noopener", "aria-label": `Open port ${p.port}` }, "Open", icon("external-link")))))
    : el("p", { class: "note" }, scanning ? "Still checking." : "None of the common ports are open."));
  if (said.length) parts.push(el("h3", {}, "Announces itself as"), el("p", { class: "note" }, said.join(", ")));
  if (d.reasons.length && !d.custom_type) parts.push(el("h3", {}, `Why "${typeOf(d)[0]}"`), el("p", { class: "note" }, d.reasons.join(". ") + "."));
  const top = box.scrollTop;
  box.replaceChildren(...parts.filter(Boolean));
  box.scrollTop = top;
}
$("scrim").addEventListener("click", close);
document.addEventListener("keydown", (e) => {
  if ($("scope").open) return;
  if (e.key === "Escape" && picked) { if (editing) { editing = false; drawDetail(); $("detail").focus(); } else close(); }
  if (e.key === "/" && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName)) { e.preventDefault(); $("search").focus(); }
  if (e.key === "Tab" && picked && narrow.matches) { // the sheet covers the page, so keep focus inside it
    const f = [...$("detail").querySelectorAll("a, button, input, select")], first = f[0], last = f[f.length - 1];
    if (e.shiftKey && (document.activeElement === first || document.activeElement === $("detail"))) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }
});

/* ---------- scanning */
function setScanning(on) {
  scanning = on;
  const b = $("scan"); b.disabled = !!on || !cidr; b.lastElementChild.textContent = on ? "Scanning" : "Scan network";
  $("progress").classList.toggle("show", !!on);
  if (!on) setTimeout(() => { if (!scanning) bar(0); }, 500);
}
const bar = (v) => { $("progress").firstElementChild.style.transform = `scaleX(${v})`; };
async function startScan() {
  if (scanning || !cidr) return;
  alertText("");
  try {
    const { started } = await post("/api/scan", { cidr });
    waiting = started ? null : cidr; draw();
  } catch (err) { alertText(err.message); }
}
async function load(want) {
  const state = await (await fetch("/api/state" + (want ? "?cidr=" + want : ""))).json();
  const changed = state.cidr !== cidr;
  networks = state.networks; cidr = state.cidr; phone = state.phone; demo = state.demo; lastScan = state.last_scan;
  $("network").replaceChildren(...networks.map((n) => el("option", { value: n.cidr }, n.cidr.replace("-", " to ") + (networks.length > 1 && n.iface !== "added" ? ` (${n.iface})` : ""))));
  $("sort").querySelector("[value=mac]").hidden = phone && !demo; // phones keep MAC addresses from apps
  $("network").value = cidr || ""; $("network").disabled = networks.length < 2;
  $("export").href = "/api/devices.csv" + (cidr ? "?cidr=" + cidr : "");
  devices.clear(); for (const d of state.devices) devices.set(d.key, d);
  setScanning(state.scanning === cidr ? state.scanning : null);
  if (cidr && (changed || !net)) buildBoard();
  if (picked) { if (!devices.has(picked)) close(); else if (!editing) drawDetail(); }
  draw();
  return state;
}
let wasDown = false;
function listen() {
  const source = new EventSource("/api/events");
  const on = (kind, fn) => source.addEventListener(kind, (e) => fn(JSON.parse(e.data)));
  source.onopen = () => { if (wasDown) { wasDown = false; alertText(""); load(cidr); } };
  source.onerror = () => { wasDown = true; alertText("Lost contact with Rollcall. Check that it is still running. This page reconnects by itself."); };
  on("start", (p) => { if (p.cidr !== cidr) return; phase = "Starting"; setScanning(p.cidr); bar(.01); cells.forEach((c) => c.classList.remove("swept")); draw(); });
  on("phase", (p) => { if (!scanning) return; phase = p.label; if (p.id === "names") bar(.5); if (p.id === "finish") bar(1); draw(); });
  on("sweep", (p) => { if (!scanning) return; sweep(p.from, p.to); bar(p.done / p.total * .45); });
  on("progress", (p) => { if (scanning) bar(.55 + p.done / p.total * .43); });
  on("device", (d) => {
    if (d.cidr !== cidr) return;
    for (const [key, other] of devices) if (key !== d.key && other.ip === d.ip && !other.mac) { devices.delete(key); if (picked === key) picked = d.key; }
    devices.set(d.key, d);
    if (d.key === picked && !editing) drawDetail();
    draw();
  });
  on("done", async (p) => {
    if (waiting) { const next = waiting === cidr; waiting = null; if (next) return startScan(); }
    if (p.cidr !== cidr) return;
    await load(cidr);
    if (p.error) alertText("The scan stopped early. " + p.error);
    else if (phone && devices.size < 2) alertText("Only this phone was found. Check that Rollcall is allowed to use the local network in your phone's settings, then scan again.");
    else toast("Scan finished");
  });
}

$("scan").addEventListener("click", startScan);
async function show(want, scan) {
  net = null; block = 0; waiting = null; alertText(""); close();
  const s = await load(want);
  if (scan || !s.last_scan) startScan();
}
$("network").addEventListener("change", (e) => show(e.target.value));
$("search").addEventListener("input", (e) => { term = e.target.value.trim().toLowerCase(); draw(); });
const prefs = {
  get(name) { try { return localStorage.getItem("rollcall-" + name); } catch { return null; } },
  set(name, value) { try { localStorage.setItem("rollcall-" + name, value); } catch { /* not saved, still applied */ } },
};
$("sort").addEventListener("change", (e) => { sortBy = e.target.value; prefs.set("sort", sortBy); draw(); });
if (order[prefs.get("sort")]) $("sort").value = sortBy = prefs.get("sort");

/* ---------- the map and the pin */
const small = matchMedia("(max-width: 48rem), (max-height: 40rem)");
function setMap(on) { $("field").classList.toggle("nomap", !on); $("map").setAttribute("aria-pressed", String(on)); prefs.set("map", on ? "yes" : "no"); }
function setPin(on) { $("field").classList.toggle("pinned", on); $("pin").setAttribute("aria-pressed", String(on)); prefs.set("pin", on ? "yes" : "no"); measure(); }
const measure = () => document.documentElement.style.setProperty("--pinned", $("field").classList.contains("pinned") ? $("field").offsetHeight + "px" : "0px");
new ResizeObserver(measure).observe($("field"));
$("map").addEventListener("click", () => setMap($("field").classList.contains("nomap")));
$("pin").addEventListener("click", () => {
  const on = !$("field").classList.contains("pinned");
  setPin(on);
  if (on && small.matches && !$("field").classList.contains("nomap")) { setMap(false); toast("Pinned. The map is hidden to leave room for the list."); }
});
if (prefs.get("map") === "no") setMap(false);
if (prefs.get("pin") === "yes") setPin(true);

/* ---------- choosing what to scan */
let kind = "range";
function setKind(next) {
  kind = next; $("scope-wrong").hidden = true;
  for (const b of $("scope").querySelectorAll("[data-kind]")) b.setAttribute("aria-pressed", String(b.dataset.kind === kind));
  $("scope-range").hidden = kind !== "range"; $("scope-subnet").hidden = kind !== "subnet";
}
function drawSaved() {
  const added = networks.filter((n) => n.iface === "added");
  $("saved").hidden = !added.length;
  $("saved").querySelector("ul").replaceChildren(...added.map((n) => el("li", {},
    el("button", { type: "button", class: "pick mono", onclick: () => { closeScope(); show(n.cidr); } }, n.cidr.replace("-", " to ")),
    el("button", { type: "button", class: "quiet", "aria-label": `Remove ${n.cidr}`, onclick: async () => {
      try {
        await post("/api/scope/remove", { cidr: n.cidr });
        if (n.cidr === cidr) { net = null; block = 0; close(); await load(); } else await load(cidr);
        drawSaved();
      } catch (err) { wrong(err.message); }
    } }, icon("trash-2")))));
}
function wrong(text) { $("scope-wrong").textContent = text; $("scope-wrong").hidden = !text; }
function closeScope() { if ($("scope").close) $("scope").close(); else $("scope").removeAttribute("open"); }
$("range").addEventListener("click", () => {
  const here = networks.find((n) => n.cidr === cidr);
  if (here) { // start from what you are looking at, without the two reserved addresses of a subnet
    const edge = cidr.includes("/") ? 1 : 0;
    $("from").value = dotted(num(here.first) + edge); $("to").value = dotted(num(here.last) - edge);
  }
  $("subnet").value = ""; setKind(kind); drawSaved();
  if ($("scope").showModal) $("scope").showModal(); else $("scope").setAttribute("open", "");
  $(kind === "range" ? "from" : "subnet").focus();
});
$("scope").addEventListener("click", (e) => { if (e.target === $("scope")) closeScope(); });
$("scope-cancel").addEventListener("click", closeScope);
for (const b of $("scope").querySelectorAll("[data-kind]")) b.addEventListener("click", () => { setKind(b.dataset.kind); $(kind === "range" ? "from" : "subnet").focus(); });
$("scope-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const subnet = $("subnet").value.trim();
  const text = kind === "range" ? `${$("from").value.trim()}-${$("to").value.trim()}` : subnet.includes("/") ? subnet : subnet + "/24";
  try { const added = await post("/api/scope", { add: text }); closeScope(); await show(added.cidr, true); }
  catch (err) { wrong(err.message); }
});
const dark = () => { const t = document.documentElement.dataset.theme; return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches; };
const themeIcon = () => $("theme").replaceChildren(icon(dark() ? "sun" : "moon"));
$("theme").addEventListener("click", () => {
  const next = dark() ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  prefs.set("theme", next);
  themeIcon();
});
themeIcon();
setInterval(draw, 30000);
// Joining another Wi-Fi network, or coming back to the app, should show the network you are on now.
document.addEventListener("visibilitychange", () => { if (!document.hidden && phone && !scanning) load(cidr).then((s) => { if (s.cidr && !s.last_scan) startScan(); }).catch(() => {}); });

/* ---------- updates, in the desktop app only */
window.rollcallDesktop?.onUpdate((u) => {
  const b = $("update"), busy = u.step === "downloading" || u.step === "installing";
  b.hidden = u.step === "none"; b.disabled = busy;
  b.lastElementChild.textContent = u.step === "downloading" ? `Downloading ${u.percent}%` : u.step === "installing" ? "Installing" : `Update to ${u.version}`;
  b.title = busy ? "" : "Downloads and installs the new version, then opens it";
  if (u.error) alertText(u.error);
});
$("update").addEventListener("click", () => { alertText(""); window.rollcallDesktop.install(); });

listen();
load().then((s) => { if (s.cidr && !s.last_scan && !s.scanning) startScan(); })
  .catch(() => alertText("Could not reach Rollcall. Check that it is still running, then reload."));
