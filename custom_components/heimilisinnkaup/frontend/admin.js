import { archive, recordRow } from "./admin-utils.js";
import { appendNodes, button, checkbox, checkedLabel, icon, input, label, node, select, values } from "./dom.js";
import { membersPanel, transferPanel } from "./data-admin.js";
import { storesPanel } from "./store-admin.js";

let iconList;
const ICON_PAGE_SIZE = 48;

function mdiIconInput(card, value) {
  const t = card.t;
  const field = input(value, { pattern: "mdi:[a-z0-9\\-]+", maxlength: 100 });
  const preview = icon(value);
  const updatePreview = () => preview.setAttribute("icon", field.value);
  field.addEventListener("input", updatePreview);

  const browse = button(t("browseIcons"), async () => {
    const picker = card.openDialog(t("browseIcons"), { wide: true });
    const search = input("", { type: "search", placeholder: "cart, basket, paper…" });
    const grid = node("div", { className: "mdi-grid" });
    const results = node("div", { className: "mdi-results" }, grid);
    const status = node("span", { role: "status" }, t("loadingIcons"));
    let matches = [];
    let remaining = 0;
    const more = button(t("moreIcons"), () => nextPage(), { style: "secondary" });
    more.hidden = true;
    picker.body.append(label(t("searchIcons"), search), results, status, more);
    results.addEventListener("scroll", () => {
      if (remaining < matches.length && results.scrollHeight - results.scrollTop - results.clientHeight < 120) {
        nextPage();
      }
    });

    function nextPage() {
      const page = matches.slice(remaining, remaining + ICON_PAGE_SIZE);
      grid.append(...page.map(({ id }) => button(id, () => {
        field.value = id;
        updatePreview();
        picker.close();
      }, { symbol: id, title: id, "aria-pressed": String(id === field.value) })));
      remaining += page.length;
      more.hidden = remaining >= matches.length;
      if (!more.hidden) return;
      if (picker.dialog.matches(":focus-within") && more === more.getRootNode().activeElement) {
        grid.lastElementChild?.focus();
      }
    }

    try {
      iconList ??= fetch("/static/mdi/iconList.json").then((response) => {
        if (!response.ok) throw new Error("Icon list unavailable");
        return response.json();
      }).then((icons) => icons.map(({ name, keywords = [] }) => ({
        id: `mdi:${name}`, search: [`mdi:${name}`, ...keywords].join(" ").toLowerCase(),
      }))).catch((error) => {
        iconList = undefined;
        throw error;
      });
      const icons = await iconList;
      if (!picker.dialog.open) return;
      const filter = () => {
        const terms = search.value.trim().toLowerCase().split(/\s+/);
        matches = icons.filter(({ search: text }) => terms.every((term) => text.includes(term)));
        remaining = 0;
        grid.replaceChildren();
        results.scrollTop = 0;
        status.textContent = matches.length ? "" : t("noIcons");
        nextPage();
      };
      search.addEventListener("input", filter);
      filter();
    } catch {
      status.textContent = t("iconsUnavailable");
    }
  }, { style: "secondary", symbol: "mdi:image-search-outline" });

  return { field, element: node("div", { className: "stack" },
    label(t("icon"), node("span", { className: "row" }, preview, field)), browse) };
}

const SECTIONS = {
  setup: ["mdi:clipboard-list-outline", setupPanel],
  catalog: ["mdi:view-list-outline", catalogPanel],
  stores: ["mdi:map-marker-outline", storesPanel],
  members: ["mdi:account-group-outline", membersPanel],
  rules: ["mdi:bell-outline", rulesPanel],
  appearance: ["mdi:palette-outline", appearancePanel],
  transfer: ["mdi:swap-vertical", transferPanel],
};

export function adminMenu(card, initial = card.snapshot.settings?.onboarded ? "catalog" : "setup") {
  const dialog = card.openDialog(card.t("settings"), { wide: true });
  adminWorkspace(card, dialog.body, initial, dialog.setError);
}

export function adminWorkspace(card, container, initial, setError) {
  const t = card.t;
  const panel = node("section", { className: "stack" });
  let nav;
  let generation = 0;
  let selected = initial;
  const open = async (key) => {
    const index = ++generation;
    selected = key;
    setError();
    const section = node("div", { className: "stack" });
    panel.replaceChildren(node("h3", {}, t(key)), section);
    nav.querySelectorAll("button").forEach((el) => {
      el.classList.toggle("primary", el.value === key);
      el.setAttribute("aria-current", el.value === key ? "true" : "false");
    });
    const refresh = () => { if (selected === key && index === generation) open(key); };
    try {
      await SECTIONS[key][1](card, section, refresh, open);
    } catch (error) {
      if (generation === index && container.isConnected) setError(card.handleError(error));
    }
  };
  nav = node("nav", { className: "admin-menu", "aria-label": t("settings") },
    Object.entries(SECTIONS).map(([id, [symbol]]) => button(t(id), () => open(id), { symbol, value: id })));
  container.append(nav, node("div", { className: "divider" }), panel);
  open(initial);
  return { selection: () => selected, refresh: () => open(selected) };
}

function setupPanel(card, panel, refresh, open) {
  const t = card.t;
  const row = (text, key) => node("li", {}, button(t(text), () => open(key), { style: "secondary", symbol: SECTIONS[key][0] }));
  const done = node("p", { role: "status" });
  const finish = button(t("confirm"), async () => {
    finish.disabled = true;
    try {
      await card.mutate("settings_save", { onboarded: true });
      done.textContent = t("saved");
    } catch (error) {
      done.textContent = card.handleError(error);
    } finally {
      finish.disabled = false;
    }
  }, { style: "primary" });
  appendNodes(panel, node("p", {}, t("setupSkip")), node("ol", { className: "summary" },
    row("setupLanguage", "appearance"), row("setupCatalog", "catalog"), row("setupStores", "stores"),
    row("setupMembers", "members"), node("li", {}, t("setupDashboard"))),
  node("div", { className: "actions left" }, finish, node("a", {
    className: "link", href: "/config/integrations/integration/heimilisinnkaup",
  }, t("configure"))), done);
}

function catalogPanel(card, panel, refresh) {
  const t = card.t;
  const products = values(card.snapshot.products).filter((item) => !item.archived && !item.temporary);
  const categories = values(card.snapshot.categories).filter((item) => !item.archived);
  const sorted = (a, b) => card.compare(a.name, b.name);
  const withIcon = (item, fallback) => node("span", { className: "catalog-name" },
    node("span", { className: "catalog-icon" }, icon(item.icon || fallback)),
    node("span", {}, item.name));
  const starter = button(t("starter"), () => {
    const dialog = card.openDialog(t("starter"));
    card.form(dialog, [node("p", {}, t("starterCheck"))], async () => {
      await card.mutate("seed", { language: card.language }); refresh();
    }, t("confirm"));
  }, { style: "secondary", symbol: "mdi:playlist-plus" });
  appendNodes(panel, node("div", { className: "actions left" }, starter),
    node("div", { className: "bar" }, node("h4", {}, t("categories")),
      button(t("newCategory"), () => editCategory(card, null, refresh), { symbol: "mdi:plus", style: "secondary" })),
    ...categories.sort(sorted).map((item) => recordRow(withIcon(item, "mdi:shape-outline"), null,
      button(t("edit"), () => editCategory(card, item, refresh), { symbol: "mdi:pencil-outline" }),
      button(t("archive"), () => archiveCategory(card, item, categories, products, refresh), { symbol: "mdi:archive-outline" }))),
    !categories.length && node("p", { className: "empty" }, t("empty")),
    node("div", { className: "bar" }, node("h4", {}, t("products")),
      button(t("newProduct"), () => editProduct(card, null, categories, refresh), { symbol: "mdi:plus", style: "secondary" })),
    ...products.sort(sorted).map((item) => recordRow(withIcon(item, "mdi:cart-outline"), card.snapshot.categories?.[item.category]?.name || t("other"),
      button(t("edit"), () => editProduct(card, item, categories, refresh), { symbol: "mdi:pencil-outline" }),
      button(t("archive"), () => archive(card, "product_archive", item, refresh), { symbol: "mdi:archive-outline" }))),
    !products.length && node("p", { className: "empty" }, t("empty")));
}

function editCategory(card, item, refresh) {
  const t = card.t;
  const dialog = card.openDialog(item?.name ?? t("newCategory"));
  const name = input(item?.name, { required: true, maxlength: 160 });
  const glyph = mdiIconInput(card, item?.icon ?? "mdi:shape-outline");
  card.form(dialog, [label(t("name"), name), glyph.element], async () => {
    await card.mutate("category_save", { ...(item && { id: item.id, revision: item.revision }), name: name.value, icon: glyph.field.value || "mdi:shape-outline" });
    refresh();
  });
}

function archiveCategory(card, item, categories, products, refresh) {
  const t = card.t;
  const move = products.some((product) => product.category === item.id);
  const options = categories.filter((candidate) => candidate.id !== item.id).map(({ id, name }) => [id, name]);
  const dialog = card.openDialog(t("archive"));
  const selectMove = select([["", t("moveProducts")], ...options], "", { required: true });
  const controls = [node("p", {}, t("archiveCheck", { name: item.name }))];
  if (move) controls.push(label(t("moveProducts"), selectMove));
  card.form(dialog, controls, async () => {
    await card.mutate("category_archive", { id: item.id, revision: item.revision, ...(move && { category: selectMove.value }) });
    refresh();
  }, t("confirm"));
}

function editProduct(card, item, categories, refresh) {
  const t = card.t;
  const dialog = card.openDialog(item?.name ?? t("newProduct"));
  if (!categories.length) {
    appendNodes(dialog.body, node("p", {}, t("noCategories")));
    return;
  }
  const name = input(item?.name, { required: true, maxlength: 160 });
  const category = select(categories.map(({ id, name }) => [id, name]), item?.category ?? categories[0].id, { required: true });
  const glyph = mdiIconInput(card, item?.icon ?? "mdi:cart-outline");
  const quantity = input(item?.default_quantity ?? 1, { type: "number", required: true, min: 1, max: 999, step: 1 });
  const unit = input(item?.unit, { maxlength: 40 });
  const preferred = card.labelledStores(item?.preferred_stores ?? []);
  card.form(dialog, [label(t("name"), name),
    node("div", { className: "columns" }, label(t("category"), category), glyph.element),
    node("div", { className: "columns" }, label(t("defaultQuantity"), quantity), label(t("unit"), unit)),
    node("fieldset", {}, node("legend", {}, t("preferred")), preferred.element)], async () => {
    await card.mutate("product_save", {
      ...(item && { id: item.id, revision: item.revision }), name: name.value, category: category.value,
      icon: glyph.field.value || "mdi:cart-outline", default_quantity: Number(quantity.value), unit: unit.value || null, preferred_stores: preferred.values(),
    });
    refresh();
  });
}

function settingsForm(card, panel, controls, payload) {
  const t = card.t;
  const revision = card.snapshot.revision;
  const save = node("button", { className: "action primary", type: "submit" }, icon("mdi:content-save-outline"), t("save"));
  const status = node("p", { className: "small-text", role: "status" });
  const form = node("form", { className: "stack" }, controls, node("div", { className: "actions left" }, save), status);
  let lastRevision = revision;
  let saved = { ...card.snapshot.settings };
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (save.disabled) return;
    save.disabled = true;
    try {
      const changed = Object.fromEntries(Object.entries(payload()).filter(([key, value]) =>
        JSON.stringify(saved[key]) !== JSON.stringify(value)));
      if (Object.keys(changed).length) {
        const result = await card.mutate("settings_save", changed, lastRevision);
        lastRevision = result?.revision ?? card.snapshot.revision;
        saved = { ...saved, ...changed };
      }
      status.textContent = t("saved");
    } catch (error) {
      status.textContent = card.handleError(error);
    } finally {
      save.disabled = false;
    }
  });
  appendNodes(panel, form);
}

function rulesPanel(card, panel) {
  const t = card.t;
  const settings = card.snapshot.settings ?? {};
  const booleans = [
    ["notifications_enabled", "notificationsEnabled", false],
    ["session_auto_close", "sessionAutoClose", true],
    ["hints_enabled", "hintsEnabled", true],
    ["store_catalog_enabled", "storeCatalogEnabled", false],
  ].map(([key, text, fallback]) => [key, text, checkbox(settings[key] ?? fallback)]);
  const numbers = [
    ["dwell_seconds", "dwell", 60, 1, 3600],
    ["cooldown_minutes", "cooldown", 30, 1, 1440],
    ["departure_minutes", "departure", 5, 1, 120],
    ["maximum_session_minutes", "sessionMax", 120, 1, 1440],
    ["history_limit", "historyLimit", 30, 1, 365],
    ["undo_hours", "undoWindow", 24, 1, 168],
    ["hint_fraction", "hintPercent", Math.round((settings.hint_fraction ?? .85) * 100), 1, 200],
  ].map(([key, text, fallback, min, max]) => [key, text, input(key === "hint_fraction" ? fallback : settings[key] ?? fallback, {
    type: "number", required: true, min, max, step: 1,
  })]);
  const path = input(settings.dashboard_path ?? "/lovelace", { maxlength: 1024, required: true, placeholder: "/lovelace" });
  const block = (group, set) => node("fieldset", {}, node("legend", {}, t(group)), set);
  const check = (index) => checkedLabel(t(booleans[index][1]), booleans[index][2]);
  const number = (index) => label(t(numbers[index][1]), numbers[index][2]);
  settingsForm(card, panel, [
    block("notificationsEnabled", [check(0), node("div", { className: "columns" }, number(0), number(1)), label(t("dashboardPath"), path)]),
    block("active", [check(1), node("div", { className: "columns" }, number(2), number(3))]),
    block("history", [check(2), node("div", { className: "columns" }, number(4), number(5), number(6))]),
    block("automationIntegration", [check(3), node("p", { className: "small-text" }, t("storeCatalogHelp"))]),
  ], () => ({
    ...Object.fromEntries(booleans.map(([key, , field]) => [key, field.checked])),
    ...Object.fromEntries(numbers.map(([key, , field]) => [key, Number(field.value) / (key === "hint_fraction" ? 100 : 1)])),
    dashboard_path: path.value.trim(),
  }));
}

function appearancePanel(card, panel) {
  const t = card.t;
  const settings = card.snapshot.settings ?? {};
  const language = select([["ha", t("systemLanguage")], ["is", "Íslenska"], ["en", "English"]], settings.language ?? "ha");
  const theme = select([["bubble", t("bubble")], ["mushroom", t("mushroom")], ["ha", t("standard")]], settings.theme ?? "bubble");
  const booleans = [
    ["show_history", "showHistory"], ["show_categories", "showCategories"],
    ["show_shopping_status", "showShoppingStatus"], ["allow_custom_items", "allowCustomItems"],
  ].map(([key, text]) => [key, text, checkbox(settings[key] ?? true)]);
  const defaults = { needed: "#af4f16", purchased: "#237049", shopping: "#2471a5" };
  const colorKeys = { needed: "neededColor", purchased: "purchasedColor", shopping: "shoppingColor" };
  const colors = Object.fromEntries(Object.entries(defaults).map(([key, color]) => [key, input(settings.colors?.[key] ?? color, { type: "color" })]));
  const used = new Set(Object.keys(settings.colors ?? {}));
  for (const [key, field] of Object.entries(colors)) field.addEventListener("input", () => used.add(key));
  const reset = button(t("resetColors"), () => {
    for (const [key, field] of Object.entries(colors)) field.value = defaults[key];
    used.clear();
  }, { style: "secondary" });
  settingsForm(card, panel, [
    node("div", { className: "columns" }, label(t("language"), language), label(t("theme"), theme)),
    node("div", { className: "columns" }, booleans.map(([, text, field]) => checkedLabel(t(text), field))),
    node("div", { className: "columns" }, Object.entries(colors).map(([key, field]) => label(t(colorKeys[key]), field))),
    node("div", { className: "actions left" }, reset),
  ], () => ({
    language: language.value, theme: theme.value, colors: Object.fromEntries([...used].map((key) => [key, colors[key].value])),
    ...Object.fromEntries(booleans.map(([key, , field]) => [key, field.checked])),
  }));
}
