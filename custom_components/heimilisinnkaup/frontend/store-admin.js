import { archive, recordRow, taskButton } from "./admin-utils.js";
import { appendNodes, button, checkbox, checkedLabel, finiteNumber, input, label, node, select, values } from "./dom.js";
import { DAYS } from "./i18n.js";

const STATUS = { existing: "linked", missing: "missing", ambiguous: "ambiguous" };
const RESULTS = { created: "zoneCreated", linked: "zoneLinked", reused: "zoneReused", review: "zoneReview", error: "zoneError" };

export function storesPanel(card, panel, refresh) {
  const t = card.t;
  const status = node("p", { role: "status" });
  const stores = values(card.snapshot.stores).filter((item) => !item.archived).sort((a, b) => card.compare(a.name, b.name));
  appendNodes(panel, node("div", { className: "actions left" },
    taskButton(card, t("directory"), () => directory(card, refresh), status, { style: "secondary", symbol: "mdi:map-search-outline" }),
    taskButton(card, t("addStore"), () => editStore(card, null, refresh), status, { style: "secondary", symbol: "mdi:plus" })),
  status,
  stores.map((store) => recordRow(store.name, [store.address, store.zone ?? t("noZone"), t(store.enabled ? "enabled" : "disabled")].filter(Boolean).join(" · "),
    taskButton(card, t("edit"), () => editStore(card, store, refresh), status, { symbol: "mdi:pencil-outline" }),
    button(t("archive"), () => archive(card, "store_archive", store, refresh), { symbol: "mdi:archive-outline" }))),
  !stores.length && node("p", { className: "empty" }, t("empty")));
}

function zoneOptions(zones, t, existing) {
  const options = zones.filter((zone) => zone.available !== false).map((zone) => [zone.entity_id, `${zone.name} · ${zone.entity_id}`]);
  if (existing && !options.some(([id]) => id === existing)) options.unshift([existing, `${existing} · ${t("unavailable")}`]);
  return options;
}

function weeklyEditor(t, hours) {
  const table = node("table", { className: "schedule" }, node("thead", {}, node("tr", {},
    node("th", { scope: "col" }, t("day")), node("th", { scope: "col" }, t("open")),
    node("th", { scope: "col" }, t("from"), " / ", t("to")))));
  const rows = node("tbody");
  const fields = [];
  const fallback = ["09:00", "20:00"];
  const pair = (from, to) => [input(from, { type: "text", required: true, inputmode: "numeric", pattern: "(?:[01][0-9]|2[0-3]):[0-5][0-9]", size: 5 }),
    input(to, { type: "text", required: true, inputmode: "numeric", pattern: "(?:(?:[01][0-9]|2[0-3]):[0-5][0-9]|24:00)", size: 5 })];
  for (const day of DAYS) {
    const original = hours?.[day] ?? [];
    const open = checkbox(original.length > 0);
    open.setAttribute("aria-label", `${t(day)} · ${t("open")}`);
    const schedule = node("div");
    const controls = [];
    const add = button(t("add"), () => { if (!open.checked) open.checked = true; insert(...fallback); update(); },
      { symbol: "mdi:plus", className: "action compact", iconOnly: true });
    const update = () => {
      schedule.hidden = !open.checked;
      for (const [, start, stop] of controls) {
        start.disabled = !open.checked;
        stop.disabled = !open.checked;
      }
    };
    const insert = (from, to) => {
      const [start, stop] = pair(from, to);
      const entry = node("div", { className: "time-pair" }, label(t("from"), start), label(t("to"), stop),
        button(t("remove"), () => {
          controls.splice(controls.findIndex(([row]) => row === entry), 1);
          entry.remove();
          if (!controls.length) { open.checked = false; update(); }
        }, { symbol: "mdi:minus", iconOnly: true, className: "action compact" }));
      controls.push([entry, start, stop]);
      schedule.append(entry);
    };
    const fill = (intervals) => {
      open.checked = intervals.length > 0;
      schedule.replaceChildren();
      controls.length = 0;
      for (const interval of intervals) insert(...interval);
      update();
    };
    const read = () => open.checked ? controls.map(([, start, stop]) => [start.value, stop.value]) : [];
    open.addEventListener("change", () => {
      if (open.checked && !controls.length) insert(...fallback);
      update();
    });
    fill(original);
    fields.push({ day, fill, read });
    rows.append(node("tr", {}, node("th", { scope: "row" }, t(day)),
      node("td", {}, open), node("td", {}, schedule, add)));
  }
  table.append(rows);
  return { element: node("fieldset", {}, node("legend", {}, t("weekly")), table,
    node("div", { className: "actions left" },
      button(t("copyMonday"), () => {
        const monday = fields[0].read();
        for (const item of fields.slice(1)) item.fill(monday);
      }, { style: "secondary" }),
      button(t("allDay"), () => fields.forEach((item) => item.fill([["00:00", "24:00"]])), { style: "secondary" }))),
  values: () => Object.fromEntries(fields.map(({ day, read }) => [day, read()])) };
}

function weeklyText(t, hours) {
  return node("dl", { className: "hours compact-hours" }, DAYS.map((day) =>
    node("div", {}, node("dt", {}, t(day)), node("dd", {}, hours?.[day]?.length ?
      hours[day].map(([from, to]) => `${from}–${to}`).join(", ") : t("closed")))));
}

async function editStore(card, store, refresh) {
  const t = card.t;
  const zones = await card.query("zones");
  const dialog = card.openDialog(store?.name ?? t("addStore"));
  const name = input(store?.name, { required: true, maxlength: 160 });
  const address = input(store?.address, { maxlength: 320 });
  const linked = select([["", t("noZone")], ...zoneOptions(zones, t, store?.zone)], store?.zone ?? "");
  const latitude = input(store?.latitude, { type: "number", min: -90, max: 90, step: "any" });
  const longitude = input(store?.longitude, { type: "number", min: -180, max: 180, step: "any" });
  const radius = input(store?.radius ?? 40, { type: "number", min: 1, max: 50000, step: "any" });
  const zoneHint = node("p", { className: "muted" }, t("linkedRadius"));
  const zoneChanged = () => {
    const choice = zones.find(({ entity_id }) => entity_id === linked.value);
    zoneHint.hidden = !choice;
    for (const [field, key] of [[latitude, "latitude"], [longitude, "longitude"], [radius, "radius"]]) {
      if (choice) field.value = choice[key] ?? "";
      field.disabled = Boolean(choice);
    }
  };
  linked.addEventListener("change", zoneChanged);
  zoneChanged();
  const active = checkbox(store?.enabled ?? true);
  const hours = weeklyEditor(t, store?.hours);
  const controls = [
    label(t("name"), name), label(t("address"), address), label(t("zone"), linked),
    node("div", { className: "columns" }, label(t("latitude"), latitude), label(t("longitude"), longitude), label(t("radius"), radius)),
    zoneHint, checkedLabel(t("enabled"), active), hours.element,
  ];
  const data = () => ({
    ...(store && { id: store.id, revision: store.revision }), name: name.value, address: address.value,
    zone: linked.value || null, enabled: active.checked, latitude: finiteNumber(latitude), longitude: finiteNumber(longitude),
    radius: finiteNumber(radius) ?? 40, hours: hours.values(),
  });
  const status = node("p", { role: "status" });
  const tools = node("div", { className: "actions left" }, taskButton(card, t("preview"), async () => {
    if (!form.reportValidity()) return;
    await previewDialog(card, { draft: data() }, () => { dialog.close(); refresh(); });
  }, status, { style: "secondary", symbol: "mdi:eye-outline" }));
  const form = card.form(dialog, [...controls, tools, status], async () => {
    await card.mutate("store_save", data());
    refresh();
  });
}

async function directory(card, refresh) {
  const t = card.t;
  const listing = await card.query("catalog");
  const dialog = card.openDialog(t("directory"), { wide: true });
  if (!listing.available) {
    appendNodes(dialog.body, node("p", {}, t("directoryMissing")));
    return;
  }
  const area = select([["", t("chooseArea")], ...listing.regions.map(({ name, count }) => [name, `${name} · ${count}`])], "");
  const results = node("div", { className: "stack" });
  let generation = 0;
  const update = async () => {
    const key = ++generation;
    results.replaceChildren();
    dialog.setError();
    if (!area.value) return;
    results.append(node("p", { role: "status" }, t("working")));
    try {
      const data = await card.query("catalog", { region: area.value });
      if (key !== generation) return;
      const listing = await card.query("zone_preview", { ids: data.stores.map(({ id }) => id) });
      if (key !== generation) return;
      const selected = new Map();
      const all = checkbox(false);
      const status = node("p", { role: "status" });
      const preview = taskButton(card, t("preview"), () => previewDialog(card, {
        ids: [...selected].filter(([, check]) => check.checked).map(([id]) => id),
      }, () => { update(); refresh(); }), status, { style: "primary", disabled: true, symbol: "mdi:eye-outline" });
      const sync = () => {
        const count = [...selected.values()].filter((control) => control.checked).length;
        all.checked = Boolean(count) && count === selected.size;
        all.indeterminate = count > 0 && !all.checked;
        preview.disabled = count === 0;
      };
      all.addEventListener("change", () => {
        for (const box of selected.values()) box.checked = all.checked;
        sync();
      });
      const rows = data.stores.map((store) => {
        const matched = listing.stores.find(({ store: row }) => row.id === store.id);
        const box = checkbox(false);
        selected.set(store.id, box);
        box.addEventListener("change", sync);
        return node("article", { className: "preview-card" },
          checkedLabel(node("span", { className: "details" }, node("strong", {}, store.name),
            node("span", { className: "meta" }, [store.chain, store.address, store.municipality, t(STATUS[matched?.status] ?? "ambiguous")].filter(Boolean).join(" · "))), box),
          node("details", {}, node("summary", {}, t("weekly")), weeklyText(t, store.hours)));
      });
      results.replaceChildren(checkedLabel(t("selectAll"), all),
        node("div", { className: "actions left" }, preview), status, rows.length ? node("div", { className: "columns directory-list" }, rows) :
          node("p", { className: "empty" }, t("empty")));
    } catch (error) {
      if (key !== generation) return;
      results.replaceChildren();
      dialog.setError(card.handleError(error));
    }
  };
  area.addEventListener("change", update);
  appendNodes(dialog.body, label(t("area"), area),
    listing.draft && node("p", { className: "muted" }, t("draftDirectory")),
    listing.attribution && node("p", { className: "muted" }, t("attribution"), " · ", listing.attribution),
    results);
}

function coordinates(t, point) {
  if (point.latitude == null || point.longitude == null) return null;
  return node("p", { className: "meta" }, node("span", {}, `${t("latitude")} ${point.latitude}`),
    node("span", {}, `${t("longitude")} ${point.longitude}`), node("span", {}, `${point.radius} m`));
}

function streetMap(t, { latitude, longitude }) {
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude) || Math.abs(latitude) > 85) return null;
  const map = node("div", { className: "stack" });
  const href = `https://www.openstreetmap.org/?mlat=${latitude}&mlon=${longitude}#map=18/${latitude}/${longitude}`;
  map.append(button(t("showStreetMap"), () => {
    const latSpan = 0.0025;
    const lonSpan = latSpan / Math.cos(latitude * Math.PI / 180);
    const bbox = [Math.max(-180, longitude - lonSpan), latitude - latSpan,
      Math.min(180, longitude + lonSpan), latitude + latSpan];
    const params = new URLSearchParams({ bbox: bbox.join(","), layer: "mapnik", marker: `${latitude},${longitude}` });
    map.replaceChildren(
      node("iframe", { className: "street-map", title: t("streetMap"), referrerpolicy: "no-referrer",
        src: `https://www.openstreetmap.org/export/embed.html?${params}` }),
      node("a", { className: "link", href, target: "_blank", rel: "noopener noreferrer" }, t("openStreetMap")),
    );
  }, { style: "secondary", symbol: "mdi:map-outline" }));
  return map;
}

function localMap(t, point, otherPoints) {
  if (point.latitude == null || point.longitude == null) return null;
  const canvas = node("canvas", { className: "map", width: 540, height: 180, role: "img", "aria-label": t("map") });
  const context = canvas.getContext("2d");
  if (!context) return canvas;
  const width = canvas.width;
  const height = canvas.height;
  const latMeters = 111_195;
  const lonMeters = latMeters * Math.max(.01, Math.cos(point.latitude * Math.PI / 180));
  const data = [point, ...otherPoints].filter((location) => location.latitude != null && location.longitude != null).map((location) => {
    const adjusted = (location.longitude - point.longitude + 540) % 360 - 180;
    return [adjusted * lonMeters, (location.latitude - point.latitude) * -latMeters, location.radius];
  });
  const scale = Math.min(...data.flatMap(([x, y, radius]) => [
    (width / 2 - 26) / (Math.abs(x) + radius),
    (height / 2 - 26) / (Math.abs(y) + radius),
  ]));
  context.strokeStyle = "#8995a566";
  context.setLineDash([3, 7]);
  for (let line = 0; line < width; line += 24) {
    context.beginPath(); context.moveTo(line, 0); context.lineTo(line, height); context.stroke();
  }
  for (let line = 0; line < height; line += 24) {
    context.beginPath(); context.moveTo(0, line); context.lineTo(width, line); context.stroke();
  }
  context.setLineDash([]);
  for (const [index, [x, y, radius]] of data.entries()) {
    const px = width / 2 + x * scale;
    const py = height / 2 + y * scale;
    context.beginPath();
    context.fillStyle = index === 0 ? "#2484bd44" : "#e5784944";
    context.strokeStyle = index === 0 ? "#2679b2" : "#ad4b28";
    context.lineWidth = 2;
    context.arc(px, py, Math.max(2, radius * scale), 0, 2 * Math.PI);
    context.fill(); context.stroke();
    context.fillStyle = context.strokeStyle;
    context.fillRect(px - 2, py - 2, 4, 4);
  }
  context.fillStyle = "#2679b2";
  context.font = "bold 14px sans-serif";
  context.fillText(t("north"), 12, 20);
  context.fillText("↑", 14, 38);
  const ruler = point.radius;
  const rulerWidth = ruler * scale;
  context.lineWidth = 1;
  context.strokeStyle = "#2679b2";
  context.beginPath();
  context.moveTo(12, height - 15);
  context.lineTo(12 + rulerWidth, height - 15);
  context.stroke();
  context.fillText(`${ruler} m`, 12, height - 21);
  return canvas;
}

async function previewDialog(card, initial, refresh) {
  const t = card.t;
  const data = { ...initial };
  let choices = structuredClone(initial.choices ?? {});
  let preview = await card.query("zone_preview", data);
  let zones = await card.query("zones");
  const dialog = card.openDialog(t("preview"), { wide: true });
  const result = node("div", { className: "stack", role: "status" });
  const entries = node("div", { className: "stack" });
  const footer = node("div", { className: "actions left" });
  const status = node("p", { role: "status" });
  const edits = new Map();
  let changed = false;
  let confirmation;
  const read = () => {
    const result = { ...choices };
    for (const [id, { zone, latitude, longitude, radius }] of edits) {
      const previous = result[id] ?? {};
      result[id] = zone.value && zone.value !== "create" ? { zone: zone.value } :
        { ...previous, zone: null, latitude: finiteNumber(latitude), longitude: finiteNumber(longitude),
          radius: finiteNumber(radius) ?? 40, ...(zone.value === "create" ? { create: true } : { create: false }) };
    }
    return result;
  };
  const currentInput = () => ({ ...data, ...(Object.keys(choices).length ? { choices } : {}) });
  const needsUpdate = () => {
    changed = true;
    confirm.disabled = true;
  };
  const render = () => {
    edits.clear();
    entries.replaceChildren(...preview.stores.map((row) => {
      const store = row.store;
      const chosen = choices[store.id] ?? {};
      const zone = select([["", t("noZone")], ...(row.can_create || chosen.create ? [["create", t("zoneNew")]] : []),
        ...zoneOptions(zones, t, row.zone?.entity_id)], chosen.create ? "create" : chosen.zone ?? row.zone?.entity_id ?? "");
      const latitude = input(store.latitude, { type: "number", min: -90, max: 90, step: "any" });
      const longitude = input(store.longitude, { type: "number", min: -180, max: 180, step: "any" });
      const radius = input(store.radius, { type: "number", min: 1, max: 50000, step: "any" });
      const updateDisabled = () => {
        for (const field of [latitude, longitude, radius]) field.disabled = Boolean(zone.value && zone.value !== "create");
      };
      zone.addEventListener("change", updateDisabled);
      updateDisabled();
      for (const field of [zone, latitude, longitude, radius]) field.addEventListener("input", needsUpdate);
      edits.set(store.id, { zone, latitude, longitude, radius });
      const mapPoints = [...row.overlaps, ...row.candidates.filter((candidate) =>
        candidate.entity_id !== row.zone?.entity_id && !row.overlaps.some((overlap) => overlap.entity_id === candidate.entity_id))];
      return node("article", { className: "preview-card" },
        node("h4", {}, store.name), node("p", { className: "meta" }, node("span", {}, store.address), node("span", {}, t(STATUS[row.status] ?? "ambiguous"))),
        node("details", {}, node("summary", {}, t("weekly")), weeklyText(t, store.hours)),
        localMap(t, store, mapPoints), streetMap(t, store), coordinates(t, store),
        row.overlaps.length > 0 && node("p", { className: "notice" }, t("overlap"), " · ",
          row.overlaps.map(({ name, distance_m }) => `${name} (${distance_m} m)`).join(", ")),
        row.candidates.length > 0 && node("p", { className: "meta" }, t("zoneCandidates"),
          row.candidates.map(({ name, entity_id }) => `${name} (${entity_id})`).join(", ")),
        label(t("zone"), zone),
        node("div", { className: "columns" }, label(t("latitude"), latitude), label(t("longitude"), longitude), label(t("radius"), radius)));
    }));
  };
  const redraw = taskButton(card, t("updatePreview"), async () => {
    if ([...entries.querySelectorAll("input")].some((field) => !field.reportValidity())) return;
    const updated = read();
    [preview, zones] = await Promise.all([card.query("zone_preview", { ...data, choices: updated }), card.query("zones")]);
    choices = updated;
    confirmation = null;
    changed = false;
    confirm.disabled = false;
    result.replaceChildren();
    render();
  }, status, { style: "secondary", symbol: "mdi:refresh" });
  const confirm = taskButton(card, t("confirm"), async () => {
    if (changed) return;
    if (!confirmation) {
      const payload = currentInput();
      const plan = await card.query("zone_prepare", payload);
      const created = {};
      for (const { id, config } of plan.create) {
        try {
          const zone = await card.hass.callWS({ type: "zone/create", ...config });
          created[id] = zone.id ?? null;
        } catch {
          created[id] = null;
        }
      }
      confirmation = { ...payload, token: plan.token, created };
    }
    const response = await card.mutate("zone_confirm", confirmation);
    confirmation = null;
    const needsReview = response.results.filter((item) => item.status === "error" || item.status === "review");
    result.replaceChildren(node("h4", {}, t("zoneSaved")), ...response.results.map(({ id, status, store }) => {
      const current = preview.stores.find((item) => item.store.id === id);
      return recordRow(store?.name ?? current?.store?.name ?? id, t(RESULTS[status] ?? "zoneReview"));
    }));
    if (needsReview.length) {
      appendNodes(result, node("p", {}, t("createZoneGuide")), ...needsReview.map(({ id }) => {
        const current = preview.stores.find((item) => item.store.id === id);
        return current && node("div", { className: "preview-card" }, node("strong", {}, current.store.name),
          coordinates(t, current.store), "mdi:cart");
      }), node("a", { className: "link", href: preview.create_path, target: "_blank", rel: "noopener" }, t("createZone")));
    } else {
      footer.replaceChildren(button(t("close"), dialog.close, { style: "primary" }));
      refresh();
    }
  }, status, { style: "primary", symbol: "mdi:check" });
  footer.append(redraw, confirm);
  render();
  appendNodes(dialog.body, entries, footer, status, result);
}
