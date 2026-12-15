/* eslint-env node */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const { test, before, after } = require("node:test");
const { chromium } = require("playwright");

const frontend = path.resolve(__dirname, "../custom_components/heimilisinnkaup/frontend");
let browser;
let server;
let origin;

before(async () => {
  server = http.createServer((request, response) => {
    const url = new URL(request.url, "http://localhost");
    if (url.pathname === "/") {
      response.setHeader("Content-Type", "text/html");
      response.end('<meta name="viewport" content="width=device-width,initial-scale=1"><style>body {margin: 7px} ha-card {display:block} @media(prefers-color-scheme:dark){:root {--primary-text-color:#f7f7f7;--card-background-color:#1a1b1d;--secondary-text-color:#d0d0d1;--divider-color:#4c4d50;--secondary-background-color:#303237;color-scheme:dark;background:#111}}</style><script type="module" src="/heimilisinnkaup-card.js"></script>');
      return;
    }
    const name = url.pathname.slice(1);
    if (!/^[a-z0-9-]+\.js$/.test(name)) return response.writeHead(404).end();
    fs.readFile(path.join(frontend, name), (error, data) => {
      if (error) return response.writeHead(404).end();
      response.setHeader("Content-Type", "application/javascript");
      response.end(data);
    });
  }).listen(0, "127.0.0.1");
  await new Promise((resolve) => server.on("listening", resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || (fs.existsSync("/usr/bin/chromium") ? "/usr/bin/chromium" : undefined), args: ["--no-sandbox"] });
});

after(async () => {
  await browser?.close();
  await new Promise((resolve) => server?.close(resolve));
});

async function fixture(page, { admin = false, language = "en", panel = false } = {}) {
  page.setDefaultTimeout(7_000);
  await page.goto(origin);
  await page.waitForFunction(() => !!customElements.get("heimilisinnkaup-card"));
  await page.evaluate(({ admin, language, panel }) => {
    const now = new Date().toISOString();
    const hours = Object.fromEntries(["mon", "tue", "wed", "thu", "fri", "sat", "sun"].map((day) => [day, [["08:00", "20:00"]]]));
    const store = { id: "store1", name: "Test store", chain: "Test chain", region: "Test region", municipality: "Test region",
      address: "Example address", hours, zone: null, latitude: 64, longitude: -21, radius: 40, enabled: true };
    const v = (id, name, category, request = null) => ({
      id, name, category, default_quantity: 1, icon: "mdi:cart-outline", unit: "pcs", preferred_stores: [],
      revision: 0, temporary: category === null, archived: false, history: [], request, undo: null,
    });
    const request = (id, quantity = 1, stores = []) => ({
      id, quantity, stores, note: "", actor: "other", at: now, unit: "pcs",
    });
    const state = {
      settings: { language, onboarded: false, dashboard_path: "/lovelace", theme: "bubble", undo_hours: 24, colors: {} },
      is_admin: admin, revision: 0, user_id: "self", time_zone: "Atlantic/Reykjavik", suggested_store: "store1",
      users: { self: "Test member", other: "Second member" }, sessions: { other: { actor: "other", at: now, store: "store1" } },
      categories: { group: { id: "group", name: "Basics" }, other: { id: "other", name: "Other basics" } },
      products: { a: v("a", "Towels", "group", request("ra", 2, ["store1"])), b: v("b", "Apples", "group", request("rb", 1, ["store2"])),
        c: v("c", "Cleaner", "other", request("rc", 1, ["store1"])), d: v("d", "Paper", "group") },
      stores: { store1: store, store2: { ...store, id: "store2", name: "Second store" } }, members: {}, batches: {}, hints: {},
    };
    let listener;
    const calls = [];
    const push = () => { state.revision++; listener?.(structuredClone(state)); };
    const purchase = (product, storeId) => {
      const request = product.request;
      const purchase = { id: `p-${product.id}`, request, actor: "self", quantity: request.quantity, unit: request.unit, at: now, store: storeId ?? null };
      product.undo = { purchase_id: purchase.id, at: now };
      product.history.push(purchase);
      product.request = null;
      product.revision++;
      return { id: product.id, revision: product.revision, purchase_id: purchase.id };
    };
    const undo = (product) => {
      product.request = product.history.pop().request;
      product.revision++;
      product.undo = null;
    };
    const card = document.createElement(panel ? "heimilisinnkaup-admin" : "heimilisinnkaup-card");
    card.setConfig({ type: "custom:heimilisinnkaup-card" });
    card.hass = {
      locale: { language }, config: { time_zone: "Atlantic/Reykjavik" },
      connection: { async subscribeMessage(callback, message) {
        calls.push(message);
        listener = callback;
        push();
        return () => { listener = undefined; };
      } },
      async callWS(message) {
        calls.push(structuredClone(message));
        if (message.type === "zone/create") return { id: "created-zone" };
        const { action, data = {} } = message;
        const product = state.products[data.id];
        let result;
        switch (action) {
          case "request": product.request = request("new-request"); product.revision++; break;
          case "edit_request": Object.assign(product.request, data.quantity == null ? {} : { quantity: data.quantity });
            if (data.note != null) product.request.note = data.note;
            if (data.stores != null) product.request.stores = data.stores;
            product.revision++; break;
          case "cancel": product.request = null; product.revision++; break;
          case "purchase": result = purchase(product, data.store); break;
          case "undo": undo(product); break;
          case "purchase_all": {
            const items = data.items.map(({ id }) => purchase(state.products[id], data.store));
            state.batches.batch = { id: "batch", at: now, items };
            result = { batch_id: "batch", items };
            break;
          }
          case "undo_batch": state.batches.batch.items.forEach(({ id }) => undo(state.products[id])); delete state.batches.batch; break;
          case "temporary": state.products.new = v("new", data.name, null, { ...request("temporary", data.quantity, data.stores), note: data.note });
            break;
          case "session_start": state.sessions.self = { actor: "self", at: now, store: data.store }; break;
          case "session_stop": delete state.sessions.self; break;
          case "settings_save": Object.assign(state.settings, data); break;
          case "seed": break;
          case "catalog": return { available: true, draft: true, attribution: "Test catalog", regions: [{ name: "Test region", count: 1 }],
            stores: data.region ? [store] : [] };
          case "zones": return [];
          case "zone_preview": return { stores: [{ store, status: "missing", zone: null, candidates: [], overlaps: [] }], create_path: "/config/zone" };
          case "zone_prepare": return { token: "zone-plan", create: [{ id: store.id, config: { name: store.name, latitude: 64, longitude: -21, radius: 40, passive: false, icon: "mdi:cart" } }] };
          case "zone_confirm": return { results: [{ id: store.id, status: "created", store }] };
          case "notify_discover": return { persons: [{ id: "person.test", name: "Test member", user_id: "self" }],
            users: [{ id: "self", name: "Test member" }], recipients: [{ kind: "action", id: "notify.test_phone", name: "Test phone",
              available: true, actions: true, binding: "example-binding" }], suggested: data.person ? ["notify.test_phone"] : [] };
          case "notify_test": return { results: [{ kind: "action", id: "notify.test_phone", ok: true }] };
          case "member_save": state.members.member = { ...data, id: "member" }; break;
          case "transfer_preview": return { revision: state.revision, scope: "catalog", digest: "example", summary: { products: 1 } };
          case "transfer_apply": return { backup: "test: backup", scope: "catalog" };
          default: throw { code: "validation_error" };
        }
        push();
        return result ?? {};
      },
    };
    document.body.append(card);
    window.fixture = { calls, state, push, v, request };
  }, { admin, language, panel });
  return page.locator(panel ? "heimilisinnkaup-admin" : "heimilisinnkaup-card");
}

test("real-time shopping, history, batch snapshots, visual editor and responsive rendering", async () => {
  const page = await browser.newPage({ viewport: { width: 360, height: 780 } });
  const card = await fixture(page);
  const assertWidth = async () => {
    const fits = await card.evaluate((element) => element.getBoundingClientRect().width + .5 >= element.shadowRoot.querySelector("ha-card").scrollWidth);
    assert.ok(fits, "card fits its viewport");
  };
  await card.getByRole("tab", { name: "Shopping list" }).waitFor();
  assert.equal(await card.getByRole("heading", { name: "Towels" }).count(), 1);
  assert.equal(await card.getByRole("button", { name: "Settings", exact: true }).count(), 0);
  assert.deepEqual(await card.locator("article h3").allTextContents(), ["Cleaner", "Towels", "Apples"]);
  await assertWidth();
  const towels = card.locator("article").filter({ has: page.getByRole("heading", { name: "Towels" }) });
  await towels.getByRole("button", { name: "Increase quantity" }).click();
  await card.getByText("3 pcs", { exact: true }).waitFor();
  await towels.getByRole("button", { name: "More actions" }).click();
  await card.getByRole("button", { name: "Edit request" }).click();
  await card.getByLabel("Note", { exact: true }).fill("<img src=x onerror=alert(1)>");
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await card.getByText("<img src=x onerror=alert(1)>", { exact: true }).waitFor();
  assert.equal(await card.locator("img").count(), 0);
  await towels.getByRole("button", { name: "Purchased", exact: true }).click();
  await card.getByRole("button", { name: "Undo", exact: true }).waitFor();
  await card.getByRole("tab", { name: "Purchase history" }).click();
  await card.getByRole("heading", { name: "Towels" }).waitFor();
  await card.getByRole("button", { name: "Undo", exact: true }).last().click();
  await card.getByRole("tab", { name: "Shopping list" }).click();
  await card.getByRole("button", { name: "Purchase all", exact: true }).click();
  await page.evaluate(() => {
    const { state, v, request, push } = window.fixture;
    state.products.extra = v("extra", "Late request", null, request("extra"));
    push();
  });
  await card.getByRole("dialog").getByRole("button", { name: "Confirm" }).click();
  await card.getByRole("heading", { name: "Late request" }).waitFor();
  const batch = await page.evaluate(() => window.fixture.calls.find(({ action }) => action === "purchase_all"));
  assert.equal(batch.data.items.length, 3);
  await card.getByRole("button", { name: "Undo all purchases" }).click();
  await card.getByRole("heading", { name: "Towels" }).waitFor();
  await card.getByRole("button", { name: "Start shopping", exact: true }).click();
  await card.getByRole("dialog").getByRole("button", { name: "Start shopping", exact: true }).click();
  await card.getByText("Test member", { exact: true }).waitFor();
  await card.getByRole("button", { name: "Finish shopping" }).click();
  await card.getByRole("button", { name: "Add temporary item" }).click();
  await card.getByLabel("Name", { exact: true }).fill("Milk");
  await card.getByRole("button", { name: "Save", exact: true }).click();
  await card.getByRole("heading", { name: "Milk" }).waitFor();
  await card.getByRole("tab", { name: "All products" }).click();
  await card.getByText("No purchases recorded").waitFor();
  await card.getByRole("button", { name: "Add to list", exact: true }).click();
  await card.getByRole("tab", { name: "Shopping list" }).click();
  await card.getByRole("heading", { name: "Paper" }).waitFor();
  for (const width of [768, 1280]) {
    await page.setViewportSize({ width, height: 800 });
    await assertWidth();
  }
  await page.emulateMedia({ colorScheme: "dark" });
  assert.equal(await card.evaluate((element) =>
    getComputedStyle(element.shadowRoot.querySelector("ha-card")).color), "rgb(247, 247, 247)");
  await page.evaluate(async () => {
    const tag = customElements.get("heimilisinnkaup-card");
    const editor = await tag.getConfigElement();
    editor.setConfig({ type: "custom:heimilisinnkaup-card" });
    editor.hass = { language: "en" };
    editor.addEventListener("config-changed", (event) => window.changed = event.detail.config);
    document.body.append(editor);
  });
  await page.getByLabel("Show purchase history").selectOption("false");
  assert.equal(await page.evaluate(() => window.changed.show_history), false);
  await page.close();
});

test("Icelandic admin panel, directory preview and creation, device confirmation and YAML preview", async () => {
  const page = await browser.newPage({ viewport: { width: 390, height: 820 }, colorScheme: "dark" });
  const panel = await fixture(page, { admin: true, language: "is", panel: true });
  await panel.getByRole("heading", { name: "Fyrsta uppsetning" }).waitFor();
  await panel.getByRole("button", { name: "Verslanir", exact: true }).click();
  await panel.getByRole("button", { name: "Bæta við íslenskum verslunum" }).click();
  await panel.getByLabel("Sveitarfélag eða svæði").selectOption("Test region");
  await panel.getByLabel("Velja allar sýnilegar").check();
  await panel.getByRole("button", { name: "Forskoða", exact: true }).click();
  await panel.getByRole("img", { name: "Staðsetning og radíus" }).waitFor();
  assert.equal(await panel.locator("iframe").count(), 0);
  await page.route("https://www.openstreetmap.org/export/embed.html?*", (route) =>
    route.fulfill({ contentType: "text/html", body: "Map preview" }));
  await panel.getByRole("button", { name: "Sýna landakort (OpenStreetMap)" }).click();
  const map = panel.locator("iframe[title='Landakort OpenStreetMap']");
  await map.waitFor();
  assert.equal(new URL(await map.getAttribute("src")).searchParams.get("marker"), "64,-21");
  await panel.getByRole("link", { name: "Opna í OpenStreetMap" }).waitFor();
  await panel.getByRole("dialog").last().locator("select").selectOption({ label: "Stofna Zone" });
  await panel.getByRole("button", { name: "Staðfesta", exact: true }).click();
  await panel.getByText("Zone stofnað").waitFor();
  const zone = await page.evaluate(() => window.fixture.calls.find(({ type }) => type === "zone/create"));
  assert.equal(zone.radius, 40);
  const preparation = await page.evaluate(() => window.fixture.calls.find(({ action }) => action === "zone_prepare"));
  assert.equal(preparation.data.choices.store1.create, true);
  assert.equal(zone.icon, "mdi:cart");
  await panel.getByRole("dialog").last().getByRole("button", { name: "Loka", exact: true }).last().click();
  await panel.getByRole("dialog").getByRole("button", { name: "Loka", exact: true }).click();
  await panel.getByRole("button", { name: "Heimilismeðlimir", exact: true }).click();
  await panel.getByRole("button", { name: "Nýr heimilismeðlimur" }).click();
  await panel.getByLabel("Person fyrir staðsetningu").selectOption("person.test");
  await panel.getByRole("button", { name: "Senda prufutilkynningu" }).click();
  await panel.getByText("Sendingarniðurstaða").waitFor();
  assert.equal(await panel.getByLabel("Ég staðfesti valin tilkynningatæki.").count(), 0);
  assert.equal(await panel.getByLabel("Heiti", { exact: true }).inputValue(), "Test member");
  await panel.getByRole("button", { name: "Vista", exact: true }).click();
  await panel.locator(".admin-row").getByText("Test member", { exact: true }).waitFor();
  assert.equal(await page.evaluate(() => window.fixture.calls.find(({ action }) => action === "member_save").data.recipients[0].confirmed), true);
  await panel.getByRole("button", { name: "Tilkynningar og innkaup", exact: true }).click();
  const catalogToggle = panel.getByRole("checkbox", { name: "Birta verslanaskrá fyrir sjálfvirkni" });
  assert.equal(await catalogToggle.isChecked(), false);
  await catalogToggle.check();
  await panel.getByRole("button", { name: "Vista", exact: true }).click();
  await page.waitForFunction(() => window.fixture.state.settings.store_catalog_enabled === true);
  await catalogToggle.uncheck();
  await panel.getByRole("button", { name: "Vista", exact: true }).click();
  await page.waitForFunction(() => window.fixture.state.settings.store_catalog_enabled === false);
  await panel.getByRole("button", { name: "Gagnaflutningur", exact: true }).click();
  await panel.getByLabel("YAML-gögn").fill("kind: example");
  await panel.getByRole("button", { name: "Forskoða", exact: true }).first().click();
  await panel.getByLabel("Beita breytingunum sem birtast í forsýn?").check();
  await panel.getByRole("button", { name: "Staðfesta", exact: true }).click();
  await panel.getByRole("button", { name: "Sækja afrit fyrir breytingar" }).waitFor();
  await page.close();
});

test("Bubble Card is the default and Mushroom can override it per card", async () => {
  const page = await browser.newPage();
  const card = await fixture(page);
  await card.getByRole("tab", { name: "Shopping list" }).waitFor();
  assert.equal(await card.getAttribute("data-theme"), "bubble");
  await card.evaluate((element) => element.setConfig({ theme: "mushroom" }));
  assert.equal(await card.getAttribute("data-theme"), "mushroom");
  assert.equal(await card.evaluate((element) =>
    getComputedStyle(element).getPropertyValue("--hi-radius").trim()), "14px");
  await card.evaluate((element) => element.setConfig({}));
  await page.evaluate(() => { window.fixture.state.settings.theme = "mushroom"; window.fixture.push(); });
  assert.equal(await card.getAttribute("data-theme"), "mushroom");
  await page.close();
});

test("holding a fixed product shows purchase history and forecast", async () => {
  const page = await browser.newPage({ viewport: { width: 390, height: 820 } });
  const card = await fixture(page);
  await card.getByRole("heading", { name: "Towels" }).waitFor();
  await page.evaluate(() => {
    window.fixture.state.hints.a = {
      last_purchase: "2026-12-01", next_purchase: "2027-01-01",
    };
    window.fixture.push();
  });
  const row = card.locator("article").filter({ hasText: "Towels" });
  const details = row.locator("[data-product-hold]");
  await details.click();
  assert.equal(await card.getByRole("dialog").count(), 0);
  await details.click({ delay: 600 });
  const dialog = card.getByRole("dialog", { name: "Towels" });
  await dialog.getByText("Dec 1, 2026").waitFor();
  await dialog.getByText("Jan 1, 2027").waitFor();
  await dialog.getByRole("button", { name: "Close" }).click();
  await row.getByRole("button", { name: "More actions" }).click();
  await dialog.getByRole("button", { name: "Purchase details" }).click();
  await dialog.getByText("Estimated next purchase").waitFor();
  await page.close();
});

test("category icon picker browses, searches and selects rendered icons", async () => {
  const page = await browser.newPage();
  await page.route("**/static/mdi/iconList.json", (route) =>
    route.fulfill({ json: [...Array.from({ length: 48 }, (_, index) => ({ name: `cart-${index}` })), { name: "toothbrush", keywords: ["dental"] }] }));
  const panel = await fixture(page, { admin: true, panel: true });
  await panel.getByRole("button", { name: "Products and categories" }).click();
  await panel.locator(".catalog-icon ha-icon[icon='mdi:shape-outline']").first().waitFor({ state: "attached" });
  await panel.locator(".admin-row").filter({ hasText: "Towels" }).locator(".catalog-icon ha-icon[icon='mdi:cart-outline']").waitFor({ state: "attached" });
  await panel.getByRole("button", { name: "New category" }).click();
  await panel.getByRole("button", { name: "Choose icon" }).click();
  const picker = panel.getByRole("dialog", { name: "Choose icon" });
  await picker.locator('ha-icon[icon="mdi:cart-0"]').waitFor({ state: "attached" });
  assert.equal(await picker.getByRole("button", { name: "mdi:toothbrush" }).count(), 0);
  await picker.locator(".mdi-results").evaluate((results) => { results.scrollTop = results.scrollHeight; });
  await picker.locator('ha-icon[icon="mdi:toothbrush"]').waitFor({ state: "attached" });
  await picker.getByRole("searchbox").fill("dental");
  assert.equal(await picker.locator(".mdi-grid button").count(), 1);
  await picker.getByRole("searchbox").clear();
  assert.equal(await picker.locator(".mdi-grid button").count(), 48);
  await picker.getByRole("searchbox").fill("dental");
  await picker.getByRole("button", { name: "mdi:toothbrush" }).click();
  assert.equal(await panel.locator("input[pattern]").inputValue(), "mdi:toothbrush");
  await page.close();
});
