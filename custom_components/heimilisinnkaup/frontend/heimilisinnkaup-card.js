import { adminMenu, adminWorkspace } from "./admin.js";
import { button, icon, input, label, multiselect, node, select, values } from "./dom.js";
import { chooseLanguage, translator } from "./i18n.js";
import { styles } from "./style.js";

const DOMAIN = "heimilisinnkaup";
const CARD = `${DOMAIN}-card`;
const SETTINGS = ["show_history", "show_categories", "show_shopping_status", "allow_custom_items"];
const TEXT_KEYS = ["showHistory", "showCategories", "showShoppingStatus", "allowCustomItems"];
const DEFAULT_SETTINGS = Object.fromEntries(SETTINGS.map((key) => [key, true]));

function errorKey(error) {
  if (["unauthorized", "forbidden"].includes(error?.code)) return "unauthorized";
  if (["conflict", "stale", "stale_revision"].includes(error?.code)) return "stale";
  if (["invalid_format", "invalid_data", "invalid_input", "validation_error"].includes(error?.code)) return "invalid";
  return "failed";
}

export class HouseholdShoppingCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.content = node("div");
    this.overlay = node("div", { className: "overlay" });
    this.shadowRoot.append(node("style", {}, styles), this.content, this.overlay);
    this.config = {};
    this.tab = "list";
    this.historyLimit = 20;
    this.connectionGeneration = 0;
    this.inFlight = new Set();
    this.retries = 0;
  }

  static getConfigElement() {
    return document.createElement(`${CARD}-editor`);
  }

  static getStubConfig() {
    return {};
  }

  getCardSize() { return 5; }

  getGridOptions() {
    return { rows: "auto", columns: 12, min_rows: 3, min_columns: 6 };
  }

  setConfig(config) {
    this.config = { ...config };
    if (this.isConnected) this.render();
  }

  set hass(hass) {
    const before = this.language;
    const old = this._hass?.connection;
    this._hass = hass;
    if (this.isConnected && old !== hass?.connection) {
      this.snapshot = null;
      this.connect();
    }
    if (this.isConnected && before !== this.language) this.render();
  }

  get hass() { return this._hass; }

  get language() {
    return chooseLanguage(this.snapshot?.settings?.language, this.hass);
  }

  get t() { return translator(this.language); }

  get timeZone() {
    return this.snapshot?.time_zone || this.hass?.config?.time_zone;
  }

  get settings() {
    return { ...DEFAULT_SETTINGS, ...this.snapshot?.settings, ...this.config };
  }

  get currentSession() {
    return this.snapshot?.sessions?.[this.snapshot.user_id];
  }

  get knownStore() {
    return this.currentSession?.store ?? this.snapshot?.suggested_store;
  }

  get storeOptions() {
    return values(this.snapshot?.stores)
      .filter((store) => !store.archived && store.enabled)
      .sort((a, b) => this.compare(a.name, b.name))
      .map((store) => [store.id, store.name]);
  }

  connectedCallback() {
    this.render();
    this.connect();
    this.timer = setInterval(() => this.updateClocks(), 15_000);
  }

  disconnectedCallback() {
    ++this.connectionGeneration;
    this.unsubscribe?.();
    this.unsubscribe = undefined;
    clearInterval(this.timer);
    clearTimeout(this.retryTimer);
  }

  async connect(retrying = false) {
    if (!retrying) this.retries = 0;
    clearTimeout(this.retryTimer);
    const generation = ++this.connectionGeneration;
    this.unsubscribe?.();
    this.unsubscribe = undefined;
    if (!this.hass?.connection?.subscribeMessage) return;
    if (!retrying) this.connectionError = null;
    this.render();
    const retry = () => {
      if (this.retries >= 5 || generation !== this.connectionGeneration) return;
      this.retryTimer = setTimeout(() => this.connect(true), 1000 * 2 ** this.retries++);
    };
    try {
      const unsubscribe = await this.hass.connection.subscribeMessage((message) => {
        if (generation !== this.connectionGeneration) return;
        const incoming = message?.event ?? message;
        if (!incoming || incoming.unavailable) {
          this.snapshot = null;
          this.overlay.querySelectorAll("dialog").forEach((dialog) => dialog.close());
          this.connectionError = { code: "unavailable" };
          retry();
        } else {
          this.retries = 0;
          this.snapshot = incoming;
          this.connectionError = null;
        }
        this.render();
      }, { type: `${DOMAIN}/subscribe` });
      if (generation !== this.connectionGeneration) {
        unsubscribe();
        return;
      }
      this.unsubscribe = unsubscribe;
    } catch (error) {
      if (generation !== this.connectionGeneration) return;
      this.connectionError = error;
      this.snapshot = null;
      this.overlay.querySelectorAll("dialog").forEach((dialog) => dialog.close());
      this.render();
      if (errorKey(error) !== "unauthorized") retry();
    }
  }

  query(action, data = {}) {
    return this.hass.callWS({ type: `${DOMAIN}/query`, action, data });
  }

  mutate(action, data = {}, revision) {
    return this.hass.callWS({
      type: `${DOMAIN}/mutate`, action, data, ...(revision == null ? {} : { revision }),
    });
  }

  handleError(error) {
    const code = errorKey(error);
    if (code === "stale") this.connect();
    return this.t(code);
  }

  async execute(action, data, notice) {
    const key = `${action}:${data.id ?? data.batch_id ?? ""}`;
    if (this.inFlight.has(key)) return;
    this.inFlight.add(key);
    try {
      const result = await this.mutate(action, data);
      if (notice) this.setNotice(notice, result);
      return result;
    } catch (error) {
      this.setNotice(this.handleError(error), null, true);
    } finally {
      this.inFlight.delete(key);
    }
  }

  setNotice(text, result, error = false) {
    this.notice = { text, result, error };
    this.render();
  }

  compare(a, b) {
    return String(a ?? "").localeCompare(String(b ?? ""), this.language);
  }

  date(at, timeOnly = false) {
    if (!at) return this.t("unknown");
    const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(at);
    const date = new Date(dateOnly ? `${at}T00:00:00Z` : at);
    if (Number.isNaN(date.getTime())) return this.t("unknown");
    const options = dateOnly ? { dateStyle: "medium", timeZone: "UTC" } : {
      ...(timeOnly ? {} : { dateStyle: "medium" }), timeStyle: "short", timeZone: this.timeZone,
    };
    return new Intl.DateTimeFormat(this.language === "is" ? "is-IS" : "en", options).format(date);
  }

  calendarDay(at) {
    if (!at) return "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(at)) return at;
    const date = new Date(at);
    if (Number.isNaN(date.getTime())) return "";
    if (!this.dayFormatter || this.formatterZone !== this.timeZone) {
      this.formatterZone = this.timeZone;
      this.dayFormatter = new Intl.DateTimeFormat("en-CA", {
        year: "numeric", month: "2-digit", day: "2-digit", timeZone: this.timeZone,
      });
    }
    const parts = this.dayFormatter.formatToParts(date);
    const fields = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
    return `${fields.year}-${fields.month}-${fields.day}`;
  }

  actorName(actor) {
    return this.snapshot.users?.[actor] || this.t("unknown");
  }

  storeName(store) {
    return this.snapshot.stores?.[store]?.name || this.t("unknownStore");
  }

  openDialog(title, { wide = false } = {}) {
    const t = this.t;
    const dialog = node("dialog", { className: wide ? "wide" : "", "aria-label": title });
    const body = node("div", { className: "dialog-content" });
    const error = node("div", { className: "dialog-error", role: "status" });
    body.append(error);
    dialog.append(node("div", { className: "dialog-head bar" }, node("h2", {}, title),
      button(t("close"), () => dialog.close(), { symbol: "mdi:close", iconOnly: true })), body);
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    this.overlay.append(dialog);
    dialog.showModal();
    return {
      dialog, body, close: () => dialog.close(),
      setError: (message) => error.replaceChildren(...(message ? [node("p", { className: "notice error" }, message)] : [])),
    };
  }

  form(dialog, controls, submit, labelText = this.t("save")) {
    const form = node("form", { className: "stack" });
    const save = node("button", { type: "submit", className: "action primary" }, labelText);
    const footer = node("div", { className: "actions" }, button(this.t("cancel"), dialog.close), save);
    form.append(...controls, footer);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (save.disabled) return;
      save.disabled = true;
      dialog.setError();
      try {
        if (await submit() !== false) dialog.close();
      } catch (error) {
        dialog.setError(this.handleError(error));
      } finally {
        save.disabled = false;
      }
    });
    dialog.body.append(form);
    return form;
  }

  labelledStores(selected = []) {
    return multiselect(this.storeOptions, selected);
  }

  preferredText(ids) {
    if (!ids?.length) return this.t("allStores");
    return ids.map((id) => this.storeName(id)).join(", ");
  }

  productQuantity(row) {
    return row.quantity == null ? this.t("unknown") : `${row.quantity}${row.unit ? ` ${row.unit}` : ""}`;
  }

  updateClocks() {
    const now = Date.now();
    for (const item of this.content.querySelectorAll("time[data-session-start]")) {
      const started = Date.parse(item.dataset.sessionStart);
      if (Number.isFinite(started)) {
        item.textContent = this.t("duration", { minutes: Math.max(0, Math.floor((now - started) / 60_000)) });
      }
    }
    for (const item of this.content.querySelectorAll("[data-undo-expires]")) {
      if (now > Number(item.dataset.undoExpires)) item.hidden = true;
    }
  }

  render() {
    if (!this.isConnected) return;
    this.dataset.theme = this.settings.theme || "bubble";
    const t = this.t;
    const focused = this.shadowRoot.activeElement?.getAttribute("data-focus");
    const card = node("ha-card", { "data-theme": this.dataset.theme });
    for (const [key, color] of Object.entries(this.settings.colors ?? {})) {
      if (["needed", "purchased", "shopping"].includes(key) && /^#[\da-f]{6}$/i.test(color)) {
        card.style.setProperty(`--hi-${key}`, color);
      }
    }
    if (!this.snapshot) {
      card.append(node("div", { className: "card" },
        node("h1", {}, t("app")), this.connectionError ? node("p", { role: "status" },
          t(errorKey(this.connectionError) === "unauthorized" ? "unauthorized" : "unavailable")) : node("p", { role: "status" }, t("connect")),
        this.connectionError && button(t("reconnect"), () => this.connect(), { style: "secondary", symbol: "mdi:refresh" })));
      this.content.replaceChildren(card);
      return;
    }
    this.history = values(this.snapshot.products).flatMap((product) => (product.history ?? []).map((purchase) => ({
      product, purchase, day: this.calendarDay(purchase.at), moment: Date.parse(purchase.at) || 0,
    })));
    this.history.sort((a, b) => b.day.localeCompare(a.day) || b.moment - a.moment);
    const pending = values(this.snapshot.products).filter((p) => !!p.request);
    const fixed = values(this.snapshot.products).filter((p) => !p.archived && !p.temporary);
    const today = this.calendarDay(new Date().toISOString());
    const oldest = new Date(Date.parse(today) - 6 * 86_400_000).toISOString().slice(0, 10);
    const recent = this.history.filter(({ day }) => day >= oldest && day <= today).length;
    const shopCount = values(this.snapshot.sessions).length;
    const tabs = ["list", "products", ...(this.settings.show_history ? ["history"] : [])];
    if (!tabs.includes(this.tab)) this.tab = "list";
    const toolbar = node("div", { className: "actions" },
      this.settings.show_shopping_status && button(t(this.currentSession ? "endSession" : "startSession"),
        () => this.currentSession ? this.execute("session_stop", {}) : this.startSession(),
        { style: "primary", symbol: this.currentSession ? "mdi:stop-circle-outline" : "mdi:cart-arrow-right", "data-focus": "session" }),
      this.snapshot.is_admin && button(t("settings"), () => adminMenu(this), { iconOnly: true, symbol: "mdi:cog-outline", "data-focus": "settings" }));
    const nav = node("nav", { className: "tabs", role: "tablist", "aria-label": t("app") }, tabs.map((tab) => button(t(tab), () => {
      this.tab = tab;
      this.render();
    }, {
      role: "tab", id: `tab-${tab}`, "aria-controls": "view", "aria-selected": String(this.tab === tab),
      tabindex: this.tab === tab ? "0" : "-1", "data-focus": `tab-${tab}`,
      onkeydown: (event) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        const current = tabs.indexOf(tab);
        const next = { ArrowLeft: (current - 1 + tabs.length) % tabs.length, ArrowRight: (current + 1) % tabs.length,
          Home: 0, End: tabs.length - 1 }[event.key];
        this.tab = tabs[next];
        this.render();
        this.shadowRoot.getElementById(`tab-${this.tab}`)?.focus();
      },
    })));
    const listShortcut = this.dataset.theme === "bubble" && this.tab === "products" &&
      node("button", { type: "button", className: "list-shortcut", onclick: () => {
        this.tab = "list";
        this.render();
        this.shadowRoot.getElementById("tab-list")?.focus();
      } }, node("span", { className: "product-icon" }, icon("mdi:cart-check")),
      node("span", { className: "details" }, node("strong", {}, t("list")),
        node("span", { className: "meta" }, pending.length ? t("neededCount", { count: pending.length }) : t("emptyList"))),
      icon("mdi:chevron-right"));
    const view = node("section", { className: "content", role: "tabpanel", id: "view", "aria-labelledby": `tab-${this.tab}` },
      this.tab === "list" ? this.listView(pending) : this.tab === "products" ? this.groupProducts(fixed, "emptyProducts") : this.historyView());
    card.append(node("div", { className: "card" },
      node("header", { className: "top" }, node("div", { className: "brand" },
        node("div", { className: "brand-icon" }, icon("mdi:cart-variant")), node("h1", {}, t("app"))), toolbar),
      node("div", { className: "badges" },
        this.badge(t("neededCount", { count: pending.length }), "needed", "mdi:format-list-bulleted"),
        this.badge(t("recentCount", { count: recent }), "purchased", "mdi:check-circle-outline"),
        this.settings.show_shopping_status && this.badge(t("activeCount", { count: shopCount }), "shopping", "mdi:cart-outline")),
      this.snapshot.is_admin && !this.snapshot.settings?.onboarded && node("div", { className: "notice" },
        node("strong", {}, t("setup")), button(t("settings"), () => adminMenu(this, "setup"), { style: "secondary" })),
      this.notice && this.noticeElement(),
      this.settings.show_shopping_status && this.sessions(),
      nav, listShortcut, view));
    this.content.replaceChildren(card);
    if (focused) {
      for (const item of this.content.querySelectorAll("[data-focus]")) {
        if (item.dataset.focus === focused) {
          item.focus({ preventScroll: true });
          break;
        }
      }
    }
    this.updateClocks();
  }

  badge(text, type, symbol) {
    return node("span", { className: `badge ${type}` }, icon(symbol), text);
  }

  noticeElement() {
    const { text, result, error } = this.notice;
    const t = this.t;
    const product = result?.id && this.snapshot.products?.[result.id];
    const purchase = product?.history?.find(({ id }) => id === result?.purchase_id);
    const expires = purchase ? this.undoExpires(product, purchase) : 0;
    const batch = result?.batch_id && this.snapshot.batches?.[result.batch_id];
    const batchExpires = batch ? this.batchExpiry(batch) : 0;
    return node("div", { className: `notice ${error ? "error" : ""}`, role: "status" }, node("span", {}, text),
      node("div", { className: "actions" },
        batchExpires > Date.now() && button(t("undoBatch"), () => this.execute("undo_batch", { batch_id: result.batch_id }, t("undone")),
          { style: "secondary", "data-undo-expires": batchExpires }),
        expires > Date.now() && button(t("undo"), () => this.execute("undo", {
          id: result.id, revision: product.revision, purchase_id: result.purchase_id,
        }, t("undone")), { style: "secondary", "data-undo-expires": expires }),
        button(t("close"), () => { this.notice = null; this.render(); }, { symbol: "mdi:close", iconOnly: true })));
  }

  sessions() {
    const sessions = values(this.snapshot.sessions);
    if (!sessions.length) return null;
    return node("section", { className: "stack", "aria-label": this.t("active") }, sessions.map((session) =>
      node("div", { className: "session" }, icon("mdi:cart-outline"),
        node("div", { className: "details" }, node("strong", {}, this.actorName(session.actor)),
          node("span", { className: "meta" }, this.storeName(session.store),
            node("time", { datetime: session.at }, this.date(session.at, true)))),
        node("time", { "data-session-start": session.at }))));
  }

  startSession() {
    const t = this.t;
    const dialog = this.openDialog(t("startSession"));
    const store = select([["auto", t("detectStore")], ["", t("unknownStore")], ...this.storeOptions], this.snapshot.suggested_store ?? "auto");
    this.form(dialog, [label(t("store"), store)], () =>
      this.mutate("session_start", store.value === "auto" ? {} : { store: store.value || null }), t("startSession"));
  }

  listView(pending) {
    const t = this.t;
    return [
      node("div", { className: "actions left" },
        this.settings.allow_custom_items && button(t("addTemporary"), () => this.editRequest(null), { style: "secondary", symbol: "mdi:plus" }),
        pending.length > 0 && button(t("buyAll"), () => this.purchaseAll(pending), { style: "secondary", symbol: "mdi:cart-check" })),
      this.groupProducts(pending, "emptyList"),
    ];
  }

  fitsHere(product) {
    const current = this.knownStore;
    return !!current && !!product.request && (!product.request.stores?.length || product.request.stores.includes(current));
  }

  groupProducts(products, empty) {
    if (!products.length) return node("p", { className: "empty" }, this.t(empty));
    const byName = (a, b) => Number(this.fitsHere(b)) - Number(this.fitsHere(a)) || this.compare(a.name, b.name);
    const ordered = [...products].sort(byName);
    if (!this.settings.show_categories) return node("div", { className: "stack" }, ordered.map((product) => this.product(product)));
    const grouped = (group) => {
      const groups = new Map();
      for (const product of group) {
        const list = groups.get(product.category ?? "") ?? [];
        list.push(product);
        groups.set(product.category ?? "", list);
      }
      return [...groups].map(([id, list]) => {
        const category = this.snapshot.categories?.[id];
        return node("section", { className: "group" }, node("h3", { className: "group-title" },
          icon(category?.icon || "mdi:shape-outline"), category?.name || this.t("other")), list.map((product) => this.product(product)));
      });
    };
    const matches = ordered.filter((product) => this.fitsHere(product));
    const others = ordered.filter((product) => !this.fitsHere(product));
    if (!matches.length || !others.length) return node("div", { className: "stack" }, grouped(ordered));
    return node("div", { className: "stack" },
      node("h3", {}, this.t("preferredHere")), grouped(matches),
      node("div", { className: "divider" }), node("h3", {}, this.t("other")), grouped(others));
  }

  product(product) {
    const t = this.t;
    const req = product.request;
    const key = { id: product.id, revision: product.revision };
    const status = node("span", { className: "status-line" }, node("span", { className: "status-icon" },
      icon(req ? "mdi:cart-arrow-down" : "mdi:check-circle-outline")), req ? `${t("pending")} · ${this.actorName(req.actor)}` : t("noRequest"));
    const latest = !req && this.history.find(({ product: item }) => item.id === product.id);
    const purchaseStatus = this.dataset.theme === "bubble" && !req && node("span", { className: "meta" },
      latest ? latest.day === this.calendarDay(new Date().toISOString()) ? t("boughtToday")
        : t("last", { date: this.date(latest.purchase.at) }) : t("neverPurchased"));
    const quantity = req && node("div", { className: "qty" },
      button(t("decrement"), () => this.execute("edit_request", { ...key, quantity: req.quantity - 1 }),
        { symbol: "mdi:minus", iconOnly: true, disabled: req.quantity == null || req.quantity <= 1, "data-focus": `${product.id}-minus` }),
      node("span", { className: "qty-output", title: t("quantity") }, this.productQuantity(req)),
      button(t("increment"), () => this.execute("edit_request", { ...key, quantity: req.quantity == null ? 1 : req.quantity + 1 }),
        { symbol: "mdi:plus", iconOnly: true, disabled: req.quantity >= 999, "data-focus": `${product.id}-plus` }));
    return node("article", { className: `item ${req ? "needed" : "purchased"}` },
      node("div", { className: "primary-details", ...(!product.temporary && this.productHold(product)) }, node("div", { className: "product-icon" }, icon(product.icon || "mdi:cart-outline")),
        node("div", { className: "details" }, node("h3", {}, product.name), purchaseStatus || status,
          req && node("div", { className: "meta" }, node("time", { datetime: req.at }, this.date(req.at)), node("span", {}, this.preferredText(req.stores)),
            this.fitsHere(product) && node("span", { className: "store-fit" }, t("preferredHere"))),
          req?.note && node("p", { className: "note" }, req.note))),
      node("div", { className: "actions" }, quantity,
        req ? button(t("bought"), () => this.execute("purchase", {
          ...key, ...(this.knownStore ? { store: this.knownStore } : {}),
        }, t("purchaseSaved")), { style: "purchase", symbol: "mdi:check", "data-focus": `${product.id}-purchase` }) :
          button(this.dataset.theme === "bubble" ? t("addToList") : t("request"), () => this.execute("request", key), { style: "request", symbol: "mdi:plus", "data-focus": `${product.id}-request` }),
        button(t("options"), () => this.productMenu(product), { iconOnly: true, symbol: "mdi:dots-vertical", "data-focus": `${product.id}-menu` })));
  }

  productHold(product) {
    let start;
    let timer;
    const cancel = () => {
      clearTimeout(timer);
      start = null;
    };
    return {
      "data-product-hold": "",
      onpointerdown: (event) => {
        if (!event.isPrimary || event.button !== 0) return;
        cancel();
        const target = event.currentTarget;
        start = { x: event.clientX, y: event.clientY };
        timer = setTimeout(() => {
          cancel();
          if (target.isConnected) this.purchaseInfo(product);
        }, 550);
      },
      onpointermove: (event) => {
        if (start && Math.hypot(event.clientX - start.x, event.clientY - start.y) > 10) cancel();
      },
      onpointerup: cancel,
      onpointercancel: cancel,
      onpointerleave: cancel,
      oncontextmenu: (event) => event.preventDefault(),
    };
  }

  purchaseInfo(product) {
    const t = this.t;
    const stats = this.snapshot.hints?.[product.id];
    const last = stats?.last_purchase ?? this.history.find(({ product: item }) => item.id === product.id)?.purchase.at;
    const detail = (label, value) => node("div", { className: "preview-card stack" },
      node("strong", {}, t(label)), node("p", {}, value));
    const dialog = this.openDialog(product.name);
    dialog.body.append(
      detail("lastPurchaseLabel", last ? this.date(last) : t("neverPurchased")),
      detail("nextPurchaseLabel", stats?.next_purchase ? this.date(stats.next_purchase) : t("forecastUnavailable")),
    );
  }

  productMenu(product) {
    const t = this.t;
    const menu = this.openDialog(product.name);
    const id = { id: product.id, revision: product.revision };
    menu.body.append(node("div", { className: "stack" },
      !product.temporary && button(t("purchaseInfo"), () => { menu.close(); this.purchaseInfo(product); },
        { symbol: "mdi:history", style: "secondary" }),
      button(t(product.request ? "editRequest" : "request"), () => { menu.close(); this.editRequest(product); },
        { symbol: product.request ? "mdi:pencil-outline" : "mdi:plus", style: "secondary" }),
      product.request && button(t("buyAt"), () => { menu.close(); this.purchaseAt(product); }, { symbol: "mdi:map-marker-outline", style: "secondary" }),
      product.request && button(t("cancelRequest"), () => { menu.close(); this.execute("cancel", id); }, { symbol: "mdi:close", style: "secondary" })));
  }

  editRequest(product) {
    const t = this.t;
    const request = product?.request;
    const dialog = this.openDialog(t(!product ? "temporary" : request ? "editRequest" : "request"));
    const name = input("", { required: true, maxlength: 160 });
    const quantity = input(request ? request.quantity ?? "" : product?.default_quantity ?? 1, {
      type: "number", min: 1, max: 999, step: 1, placeholder: t("unknown"),
    });
    const unit = input("", { maxlength: 40 });
    const note = node("textarea", { maxlength: 1000, rows: 3, value: request?.note ?? "" });
    const preferred = this.labelledStores(request?.stores ?? product?.preferred_stores ?? []);
    const control = [label(t("quantity"), quantity), label(t("note"), note)];
    if (!product) control.unshift(label(t("name"), name), label(t("unit"), unit));
    control.push(node("fieldset", {}, node("legend", {}, t("preferred")), preferred.element,
      node("p", { className: "muted" }, t("allStores"))));
    this.form(dialog, control, () => {
      const edited = { note: note.value, stores: preferred.values() };
      if (quantity.value) edited.quantity = Number(quantity.value);
      return product ? this.mutate(request ? "edit_request" : "request",
        { id: product.id, revision: product.revision, ...edited }) : this.mutate("temporary",
        { name: name.value, unit: unit.value || null, ...edited });
    });
  }

  purchaseAt(product) {
    const dialog = this.openDialog(this.t("buyAt"));
    const store = select([["", this.t("unknownStore")], ...this.storeOptions], this.knownStore ?? "");
    this.form(dialog, [label(this.t("store"), store)], async () => {
      const result = await this.mutate("purchase", { id: product.id, revision: product.revision, ...(store.value ? { store: store.value } : {}) });
      this.setNotice(this.t("purchaseSaved"), result);
    }, this.t("bought"));
  }

  purchaseAll(products) {
    const t = this.t;
    const items = products.map(({ id, revision }) => ({ id, revision }));
    const dialog = this.openDialog(t("buyAll"));
    const store = select([["", t("unknownStore")], ...this.storeOptions], this.knownStore ?? "");
    this.form(dialog, [
      node("p", {}, t("buyAllCheck", { count: items.length })),
      node("ul", { className: "summary" }, products.map((product) => node("li", {}, product.name))),
      label(t("store"), store),
    ], async () => {
      const result = await this.mutate("purchase_all", { items, ...(store.value ? { store: store.value } : {}) });
      this.setNotice(t("purchaseSaved"), result);
    }, t("confirm"));
  }

  undoExpires(product, purchase) {
    if (!product.undo || product.undo.purchase_id !== purchase.id || product.request) return 0;
    return Date.parse(purchase.at) + (this.snapshot.settings?.undo_hours ?? 24) * 3_600_000;
  }

  batchExpiry(batch) {
    if (!batch.items?.length) return 0;
    return Math.min(...batch.items.map(({ id, purchase_id }) => {
      const product = this.snapshot.products?.[id];
      const purchase = product?.history?.find((record) => record.id === purchase_id);
      return purchase ? this.undoExpires(product, purchase) : 0;
    }));
  }

  historyView() {
    const t = this.t;
    const eligibleBatches = new Map();
    for (const batch of values(this.snapshot.batches)) {
      const expires = this.batchExpiry(batch);
      if (expires > Date.now()) eligibleBatches.set(batch.items[0].purchase_id, { batch, expires });
    }
    const purchases = this.history.slice(0, this.historyLimit).map(({ product, purchase }) => {
      const expires = this.undoExpires(product, purchase);
      const batch = eligibleBatches.get(purchase.id);
      return node("article", { className: "item purchased" }, node("div", { className: "primary-details" },
        node("div", { className: "product-icon" }, icon(product.icon || "mdi:check-circle-outline")),
        node("div", { className: "details" }, node("h3", {}, product.name),
          node("div", { className: "meta" }, this.productQuantity(purchase), this.actorName(purchase.actor),
            node("time", { datetime: purchase.at }, this.date(purchase.at)), this.storeName(purchase.store)))),
        node("div", { className: "actions" },
          expires > Date.now() && button(t("undo"), () => this.execute("undo", {
            id: product.id, revision: product.revision, purchase_id: purchase.id,
          }, t("undone")), { style: "secondary", "data-undo-expires": expires }),
          batch && button(t("undoBatch"), () => this.execute("undo_batch", { batch_id: batch.batch.id }, t("undone")),
            { style: "secondary", "data-undo-expires": batch.expires })));
    });
    const hintEntries = Object.entries(this.snapshot.hints ?? {});
    return [
      purchases.length ? purchases : node("p", { className: "empty" }, t("emptyHistory")),
      this.history.length > this.historyLimit && button(t("more"), () => { this.historyLimit += 20; this.render(); }, { style: "secondary" }),
      hintEntries.length > 0 && node("section", { className: "stack" }, node("h3", {}, t("estimates")),
        hintEntries.map(([id, hint]) => {
          const product = this.snapshot.products?.[id];
          if (!product || product.archived) return null;
          const localized = (number) => new Intl.NumberFormat(this.language, { maximumFractionDigits: 1 }).format(number);
          return node("article", { className: "preview-card" }, node("h4", {}, product.name),
            hint.last_purchase && node("span", { className: "meta" }, t("last", { date: this.date(hint.last_purchase) })),
            hint.average_days > 0 && node("div", { className: "progress" },
              node("span", { className: "meta" }, t("average", { days: localized(hint.average_days) }),
                t("since", { days: localized(hint.days_since) })),
              node("progress", { value: Math.max(0, Math.min(hint.average_days, hint.days_since)),
                max: hint.average_days, "aria-label": t("estimates") })),
            hint.check_stock && this.badge(t("checkStock"), "needed", "mdi:clipboard-check-outline"));
        })),
    ];
  }
}

class HouseholdShoppingEditor extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.config = {};
  }

  setConfig(config) {
    this.config = { ...config };
    this.render();
  }

  set hass(hass) {
    const before = chooseLanguage(this.siteLanguage, this._hass);
    const previous = this._hass?.connection;
    this._hass = hass;
    if (before !== chooseLanguage(this.siteLanguage, hass)) this.render();
    if (!hass?.callWS || (this.editorLoaded && previous === hass.connection)) return;
    this.editorLoaded = true;
    const connection = hass.connection;
    hass.callWS({ type: `${DOMAIN}/get` }).then((snapshot) => {
      if (this._hass?.connection !== connection) return;
      const before = chooseLanguage(this.siteLanguage, this._hass);
      this.siteLanguage = snapshot.settings?.language;
      if (before !== chooseLanguage(this.siteLanguage, this._hass)) this.render();
    }).catch(() => {});

  }

  render() {
    const t = translator(chooseLanguage(this.siteLanguage, this._hass));
    const form = node("div", { className: "stack" });
    const set = (key, value) => {
      if (value === "") delete this.config[key];
      else this.config[key] = value === "true" ? true : value === "false" ? false : value;
      this.dispatchEvent(new CustomEvent("config-changed", {
        detail: { config: { ...this.config } }, bubbles: true, composed: true,
      }));
    };
    SETTINGS.forEach((key, index) => {
      const drop = select([["", t("inherit")], ["true", t("yes")], ["false", t("no")]],
        this.config[key] === undefined ? "" : String(this.config[key]));
      drop.addEventListener("change", () => set(key, drop.value));
      form.append(label(t(TEXT_KEYS[index]), drop));
    });
    const theme = select([["", t("inherit")], ["bubble", t("bubble")], ["mushroom", t("mushroom")], ["ha", t("standard")]], this.config.theme ?? "");
    theme.addEventListener("change", () => set("theme", theme.value));
    form.append(label(t("theme"), theme));
    this.shadowRoot.replaceChildren(node("style", {}, styles), form);
  }
}

if (!customElements.get(CARD)) customElements.define(CARD, HouseholdShoppingCard);
if (!customElements.get(`${CARD}-editor`)) customElements.define(`${CARD}-editor`, HouseholdShoppingEditor);
window.customCards ??= [];
if (!window.customCards.some(({ type }) => type === CARD)) {
  window.customCards.push({ type: CARD, name: "Heimilisinnkaup", description: "Heimilisinnkaup · Household shopping", preview: true });
}

class HouseholdShoppingAdmin extends HouseholdShoppingCard {
  render() {
    this.dataset.theme = this.settings.theme || "bubble";
    if (!this.isConnected) return;
    if (!this.snapshot) {
      this.adminView = null;
      super.render();
      return;
    }
    const t = this.t;
    if (!this.snapshot.is_admin) {
      this.adminView = null;
      this.content.replaceChildren(node("ha-card", { className: "card" }, node("p", { role: "alert" }, t("unauthorized"))));
      return;
    }
    if (this.adminView?.language === this.language) return;
    const selected = this.adminView?.controller.selection() ?? (this.snapshot.settings?.onboarded ? "catalog" : "setup");
    const content = node("div", { className: "stack" });
    const error = node("div", { className: "dialog-error", role: "status" });
    this.content.replaceChildren(node("div", { className: "admin-page" },
      node("ha-card", { className: "card" }, node("header", { className: "brand" },
        node("div", { className: "brand-icon" }, icon("mdi:cart-variant")),
        node("div", { className: "details" }, node("h1", {}, t("app")), node("p", { className: "muted" }, t("settings")))),
      error, content)));
    const controller = adminWorkspace(this, content, selected, (message) => {
      error.replaceChildren(...(message ? [node("p", { className: "notice error" }, message)] : []));
    });
    this.adminView = { language: this.language, controller };
  }
}

if (!customElements.get(`${DOMAIN}-admin`)) customElements.define(`${DOMAIN}-admin`, HouseholdShoppingAdmin);
