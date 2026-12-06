import { button, node } from "./dom.js";

export function recordRow(name, detail, ...actions) {
  return node("article", { className: "admin-row" }, node("div", { className: "details" },
    node("strong", {}, name), detail && node("span", { className: "meta" }, detail)),
  node("div", { className: "actions" }, actions));
}

export function archive(card, action, item, refresh) {
  const t = card.t;
  const dialog = card.openDialog(t(action === "member_remove" ? "remove" : "archive"));
  card.form(dialog, [node("p", {}, t(action === "member_remove" ? "removeMember" : "archiveCheck", { name: item.name }))], async () => {
    await card.mutate(action, { id: item.id, ...(item.revision == null ? {} : { revision: item.revision }) });
    refresh();
  }, t("confirm"));
}

export function taskButton(card, text, action, status, options = {}) {
  const control = button(text, async () => {
    if (control.disabled) return;
    control.disabled = true;
    status.textContent = "";
    try {
      await action();
    } catch (error) {
      status.textContent = card.handleError(error);
    } finally {
      control.disabled = false;
    }
  }, options);
  return control;
}
