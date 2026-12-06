export function node(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value == null || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") {
      element.addEventListener(key.slice(2), value);
    } else if (key === "className" || key === "value" || key === "checked") {
      element[key] = value;
    } else {
      element.setAttribute(key, value === true ? "" : String(value));
    }
  }
  return appendNodes(element, ...children);
}

export function appendNodes(parent, ...children) {
  for (const child of children.flat(Infinity)) {
    if (child != null && child !== false) parent.append(child instanceof Node ? child : String(child));
  }
  return parent;
}

export function icon(name) {
  return node("ha-icon", { icon: name, "aria-hidden": "true" });
}

export function button(label, action, { style = "", symbol, iconOnly = false, ...props } = {}) {
  return node("button", {
    type: "button", className: `action ${style}`, onclick: action,
    ...(iconOnly ? { "aria-label": label, title: label } : {}), ...props,
  }, symbol && icon(symbol), iconOnly ? null : label);
}

export function label(text, control) {
  return node("label", { className: "field" }, node("span", {}, text), control);
}

export function checkedLabel(text, control) {
  return node("label", { className: "check" }, control, node("span", {}, text));
}

export function input(value = "", props = {}) {
  return node("input", { ...props, value: value ?? "" });
}

export function checkbox(checked) {
  return node("input", { type: "checkbox", checked: !!checked });
}

export function select(options, value, props = {}) {
  const element = node("select", props);
  for (const [key, name] of options) {
    element.append(node("option", { value: key }, name));
  }
  if (value != null) element.value = value;
  return element;
}

export function multiselect(options, selected = []) {
  const element = node("div", { className: "choices" });
  const fields = options.map(([id, name]) => {
    const control = checkbox(selected.includes(id));
    element.append(checkedLabel(name, control));
    return [id, control];
  });
  return { element, values: () => fields.filter(([, control]) => control.checked).map(([id]) => id) };
}

export function values(object) {
  return Object.values(object ?? {});
}

export function finiteNumber(field) {
  return field.value === "" ? null : Number(field.value);
}
