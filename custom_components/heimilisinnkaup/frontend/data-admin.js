import { archive, recordRow, taskButton } from "./admin-utils.js";
import { appendNodes, button, checkbox, checkedLabel, input, label, node, select, values } from "./dom.js";

export function membersPanel(card, panel, refresh) {
  const t = card.t;
  const status = node("p", { role: "status" });
  const members = values(card.snapshot.members).sort((a, b) => card.compare(a.name, b.name));
  appendNodes(panel, node("div", { className: "actions left" },
    taskButton(card, t("newMember"), () => editMember(card, null, refresh), status, { symbol: "mdi:account-plus-outline", style: "secondary" })),
  status, !members.length && node("p", { className: "empty" }, t("empty")), members.map((item) => recordRow(item.name,
    [card.snapshot.users?.[item.user_id], item.person, t(item.mode)].filter(Boolean).join(" · "),
    taskButton(card, t("edit"), () => editMember(card, item, refresh), status, { symbol: "mdi:pencil-outline" }),
    button(t("remove"), () => archive(card, "member_remove", item, refresh), { symbol: "mdi:account-remove-outline" }))));
}

async function editMember(card, member, refresh) {
  const t = card.t;
  const initial = await card.query("notify_discover", member?.person ? { person: member.person } : {});
  const dialog = card.openDialog(member?.name ?? t("newMember"));
  const name = input(member?.name, { required: true, maxlength: 160 });
  const user = select([["", t("unknown")], ...initial.users.map(({ id, name }) => [id, name])], member?.user_id ?? "");
  const person = select([["", t("unknown")], ...initial.persons.map(({ id, name }) => [id, `${name} · ${id}`])], member?.person ?? "");
  const mode = select([["auto", t("auto")], ["manual", t("manual")], ["off", t("off")]], member?.mode ?? "auto");
  const checked = new Map((member?.recipients ?? []).map((item) => [`${item.kind}:${item.id}`, item]));
  const replaced = new Set();
  for (const [key, prior] of checked) {
    const current = initial.recipients.find(({ kind, id }) => `${kind}:${id}` === key);
    if (current?.binding && prior.binding !== current.binding) {
      checked.delete(key);
      replaced.add(key);
    }
  }
  const confirm = checkbox(!replaced.size && checked.size > 0 && [...checked.values()].every((item) => item.confirmed));
  const recipients = node("fieldset", {}, node("legend", {}, t("notificationMode")));
  const items = node("div", { className: "choices" });
  const results = node("div", { className: "stack", role: "status" });
  const status = node("p", { role: "status" });
  let discovery = initial;
  let discoveryId = 0;
  const visibleRecipients = () => {
    if (mode.value === "off") return [];
    const all = new Map(discovery.recipients.map((item) => [`${item.kind}:${item.id}`, item]));
    for (const [key, item] of checked) {
      if (!all.has(key)) all.set(key, { ...item, name: item.id, available: false });
    }
    return [...all.values()].filter((item) => mode.value === "manual" || discovery.suggested.includes(item.id) || checked.has(`${item.kind}:${item.id}`) || replaced.has(`${item.kind}:${item.id}`));
  };
  const selected = (confirmed) => mode.value === "off" ? [] : [...checked.values()].map(({ kind, id, binding }) => ({
    kind, id, confirmed, ...(binding ? { binding } : {}),
  }));
  const render = () => {
    recipients.hidden = mode.value === "off";
    const list = visibleRecipients();
    items.replaceChildren(...list.map((item) => {
      const key = `${item.kind}:${item.id}`;
      const box = checkbox(checked.has(key));
      box.disabled = !item.available && !checked.has(key);
      const details = [t(item.kind === "entity" ? "notifyEntity" : "notifyAction"), item.id,
        discovery.suggested.includes(item.id) && t("suggestedDevice"),
        replaced.has(key) && t("deviceReplaced"),
        !item.available ? t("unavailableDevice") : t(item.actions ? "actionable" : "unknownCapability")];
      box.addEventListener("change", () => {
        if (box.checked) checked.set(key, item);
        else checked.delete(key);
        confirm.checked = false;
        results.replaceChildren();
      });
      return checkedLabel(node("span", { className: "details" }, node("strong", {}, item.name),
        node("span", { className: "meta" }, details.filter(Boolean).join(" · "))), box);
    }));
    if (!list.length) items.append(node("p", { className: "empty" }, t("noRecipients")));
  };
  const suggest = () => {
    if (mode.value !== "auto" || checked.size || replaced.size || discovery.suggested.length !== 1) return;
    const item = discovery.recipients.find(({ id, available }) => id === discovery.suggested[0] && available);
    if (item) checked.set(`${item.kind}:${item.id}`, item);
  };
  const updatePerson = async () => {
    const id = ++discoveryId;
    const current = initial.persons.find(({ id }) => id === person.value);
    if (current?.user_id && !user.value) user.value = current.user_id;
    if (current?.name && !name.value) name.value = current.name;
    try {
      const response = await card.query("notify_discover", person.value ? { person: person.value } : {});
      if (id !== discoveryId) return;
      discovery = response;
      suggest();
      render();
      dialog.setError();
    } catch (error) {
      if (id === discoveryId) dialog.setError(card.handleError(error));
    }
  };
  person.addEventListener("change", () => {
    checked.clear();
    replaced.clear();
    confirm.checked = false;
    results.replaceChildren();
    updatePerson();
  });
  mode.addEventListener("change", () => {
    if (mode.value !== member?.mode) confirm.checked = false;
    suggest();
    render();
  });
  user.addEventListener("change", () => {
    confirm.checked = false;
    if (!name.value) name.value = initial.users.find(({ id }) => id === user.value)?.name || "";
  });
  const test = taskButton(card, t("test"), async () => {
    if (checked.size === 0) {
      status.textContent = t("noRecipients");
      return;
    }
    const response = await card.query("notify_test", {
      recipients: selected(true), language: card.language,
      dashboard_path: card.snapshot.settings?.dashboard_path || "/lovelace",
    });
    results.replaceChildren(node("h4", {}, t("testSummary")), ...response.results.map((result) =>
      node("p", {}, result.id, " · ", t(result.ok ? "testSent" : result.error === "unavailable" ? "unavailableDevice" : "testFailed"))));
  }, status, { style: "secondary", symbol: "mdi:bell-ring-outline" });
  recipients.append(items, checkedLabel(t("confirmDevices"), confirm), node("div", { className: "actions left" }, test), status, results);
  suggest();
  render();
  card.form(dialog, [label(t("name"), name), node("div", { className: "columns" },
    label(t("haUser"), user), label(t("haPerson"), person)), label(t("notificationMode"), mode), recipients], async () => {
    if (mode.value !== "off" && checked.size && !confirm.checked) {
      dialog.setError(t("confirmDevices"));
      return false;
    }
    await card.mutate("member_save", {
      ...(member ? { id: member.id, revision: member.revision } : {}), name: name.value, person: person.value || null,
      user_id: user.value || null, mode: mode.value, recipients: selected(confirm.checked),
    });
    refresh();
  });
}

const scopeKeys = { catalog: "importCatalog", settings: "importSettings", history: "importHistory", backup: "backup" };
const summaryKeys = {
  products: "countProducts", categories: "countCategories", history: "countPurchases",
  temporary_products: "countTemporary", stores: "countStores", members: "countMembers",
  settings: "settings", batches: "countBatches", legacy_migrations: "countMigrations",
  requests: "countRequests", purchases: "countPurchases", already_imported: "countAlreadyImported",
  skipped: "countSkipped", imported: "countImported",
};

function downloads(text, filename) {
  const item = document.createElement("a");
  const url = URL.createObjectURL(new Blob([text], { type: "application/yaml" }));
  item.href = url;
  item.download = filename;
  item.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function transferPanel(card, panel) {
  const t = card.t;
  const scope = select(Object.entries(scopeKeys).map(([key, text]) => [key, t(text)]), "catalog");
  const status = node("p", { role: "status" });
  const file = input("", { type: "file", accept: ".yaml,.yml,text/yaml,application/yaml" });
  const text = node("textarea", { rows: 5, spellcheck: "false" });
  const legacy = input("todo.heimilisvorur", { pattern: "todo\\.[a-z0-9_]+", required: true });
  file.addEventListener("change", async () => {
    if (file.files[0]) text.value = await file.files[0].text();
  });
  appendNodes(panel, node("fieldset", {}, node("legend", {}, t("export")), label(t("scope"), scope),
    node("div", { className: "actions left" }, taskButton(card, t("download"), async () => {
      const result = await card.query("transfer_export", { scope: scope.value });
      downloads(result.text, `heimilisinnkaup-${result.scope}.yaml`);
    }, status, { style: "secondary", symbol: "mdi:download-outline" }))),
  node("fieldset", {}, node("legend", {}, t("import")), label(t("chooseFile"), file), label(t("yaml"), text),
    node("div", { className: "actions left" }, taskButton(card, t("preview"), async () => {
      const original = text.value;
      const result = await card.query("transfer_preview", { text: original });
      transferPreview(card, result, original);
    }, status, { style: "secondary", symbol: "mdi:eye-outline" }))),
  node("fieldset", {}, node("legend", {}, t("legacy")), label(t("legacyEntity"), legacy),
    node("div", { className: "actions left" }, taskButton(card, t("preview"), async () => {
      if (!legacy.reportValidity()) return;
      const result = await card.query("legacy_preview", { entity_id: legacy.value });
      transferPreview(card, result);
    }, status, { style: "secondary", symbol: "mdi:eye-outline" }))), status);
}

function transferPreview(card, result, text) {
  const t = card.t;
  const legacy = text === undefined;
  const dialog = card.openDialog(t("importPreview"));
  const footer = node("div", { className: "actions left" });
  const notice = node("p", { role: "status" });
  const confirmed = checkbox(false);
  const apply = taskButton(card, t(legacy ? "import" : result.scope === "backup" ? "restore" : "confirm"), async () => {
    const confirmation = { revision: result.revision, digest: result.digest, confirmed: true };
    const applied = legacy ? await card.mutate("legacy_apply", { entity_id: result.entity_id, ...confirmation }) :
      await card.mutate("transfer_apply", { text, ...confirmation });
    footer.replaceChildren(button(t("downloadBackup"), () => downloads(applied.backup, "heimilisinnkaup-backup.yaml"), {
      style: "secondary", symbol: "mdi:download-outline",
    }));
    notice.textContent = t("saved");
    confirmed.disabled = true;
  }, notice, { style: "primary", disabled: true });
  confirmed.addEventListener("change", () => apply.disabled = !confirmed.checked);
  if (result.scope) appendNodes(dialog.body, node("strong", {}, t(scopeKeys[result.scope] ?? "import")));
  appendNodes(dialog.body, node("ul", { className: "summary" }, Object.entries(result.summary ?? {}).map(([key, count]) =>
    node("li", {}, t(summaryKeys[key] ?? key), " · ", String(count)))),
  result.warnings?.length > 0 && node("div", { className: "notice" }, node("ul", { className: "summary" }, result.warnings.map((warning) =>
    node("li", {}, t(warning))))),
  result.items?.length > 0 && node("div", { className: "choices" }, result.items.map((item) =>
    recordRow(item.name, [t(item.status), item.last_purchase && card.date(item.last_purchase), t(item.result)].filter(Boolean).join(" · ")))),
  checkedLabel(t("importCheck"), confirmed),
  footer, notice);
  if (result.backup) footer.append(button(t("downloadBackup"), () => downloads(result.backup, "heimilisinnkaup-backup.yaml"), {
    style: "secondary", symbol: "mdi:download-outline",
  }));
  footer.append(apply);
}
