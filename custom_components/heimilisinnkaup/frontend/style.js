export const styles = `
  :host {
    display: block;
    color: var(--primary-text-color);
    --hi-surface: var(--ha-card-background, var(--card-background-color, #fff));
    --hi-muted: var(--secondary-text-color, #60666c);
    --hi-line: var(--divider-color, #d9dde0);
    --hi-chip: var(--secondary-background-color, #f2f4f5);
    --hi-needed: var(--warning-color, #af4f16);
    --hi-purchased: var(--success-color, #237049);
    --hi-shopping: var(--primary-color, #2471a5);
    --hi-radius: 23px;
  }
  *, :before, :after { box-sizing: border-box; }
  ha-card { color: var(--primary-text-color); overflow: hidden; }
  ha-card[data-theme="ha"] { --hi-radius: 9px; }
  section, article, header, footer, nav { min-width: 0; }
  p, h1, h2, h3, h4 { margin: 0; }
  p, .text, .note { overflow-wrap: anywhere; }
  h1 { font-size: 1.4rem; font-weight: 670; letter-spacing: -.025em; }
  h2 { font-size: 1.15rem; font-weight: 650; }
  h3 { font-size: .98rem; line-height: 1.35; }
  h4 { font-size: .95rem; }
  .admin-page { max-width: 69rem; margin-inline: auto; padding: clamp(8px, 3vw, 22px); }
  .card { display: grid; gap: 15px; padding: clamp(13px, 3.3vw, 22px); }
  .top, .row, .actions, .group-title, .bar, .badge, .session { display: flex; align-items: center; gap: 8px; }
  .top, .bar { justify-content: space-between; flex-wrap: wrap; }
  .top { align-items: stretch; }
  .brand { display: flex; align-items: center; min-width: 0; gap: 10px; }
  .brand-icon, .product-icon {
    display: grid; width: 44px; height: 44px; flex: none; place-items: center; border-radius: 16px;
    color: var(--primary-text-color); background: var(--hi-chip);
  }
  .brand-icon { background: color-mix(in srgb, var(--hi-shopping) 16%, transparent); }
  .brand-icon ha-icon { color: var(--hi-shopping); }
  .actions, .row { flex-wrap: wrap; }
  .actions { justify-content: flex-end; }
  .left { justify-content: flex-start; }
  .badge { width: fit-content; font-size: .86rem; line-height: 1.3; padding: 6px 11px; border-radius: 999px; }
  .badge.needed { background: color-mix(in srgb, var(--hi-needed) 15%, transparent); }
  .badge.purchased { background: color-mix(in srgb, var(--hi-purchased) 15%, transparent); }
  .badge.shopping { background: color-mix(in srgb, var(--hi-shopping) 16%, transparent); }
  .badge.needed ha-icon, .needed .status-icon { color: var(--hi-needed); }
  .badge.purchased ha-icon, .purchased .status-icon { color: var(--hi-purchased); }
  .badge.shopping ha-icon { color: var(--hi-shopping); }
  .badge ha-icon, .group-title ha-icon { --mdc-icon-size: 17px; }
  .tabs { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 4px; padding: 4px; border-radius: var(--hi-radius); background: var(--hi-chip); }
  .tabs button { text-align: center; justify-content: center; border-radius: max(6px, calc(var(--hi-radius) - 4px)); line-height: 1.2; }
  .tabs button[aria-selected="true"] { background: var(--hi-surface); box-shadow: 0 1px 4px #0001; }
  .divider { border-top: 1px solid var(--hi-line); margin: 3px 0; }
  .action, .link {
    appearance: none; font: inherit; color: inherit; line-height: 1.3; cursor: pointer;
    text-decoration: none; border: 1px solid transparent; background: transparent; min-height: 44px;
    display: inline-flex; align-items: center; justify-content: center; gap: 7px; border-radius: 14px; padding: 6px 10px;
  }
  .action:hover, .link:hover { background: var(--hi-chip); }
  .action:active { filter: brightness(.94); }
  .action:focus-visible, .link:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible, summary:focus-visible {
    outline: 2px solid var(--primary-color, #2471a5); outline-offset: 2px;
  }
  .action:disabled { opacity: .56; cursor: default; }
  .action[aria-label] { min-width: 44px; }
  .action.primary { background: color-mix(in srgb, var(--hi-shopping) 16%, transparent); font-weight: 640; }
  .action.purchase { background: color-mix(in srgb, var(--hi-purchased) 15%, transparent); font-weight: 630; }
  .action.request { background: color-mix(in srgb, var(--hi-needed) 15%, transparent); font-weight: 630; }
  .action.purchase ha-icon { color: var(--hi-purchased); }
  .action.danger { border-color: var(--error-color, #b33030); }
  .action.secondary, .link { border-color: var(--hi-line); }
  .content, .stack, .group, .extra, .dialog-content { display: grid; gap: 11px; }
  .group-title { padding: 2px 3px; }
  .item, .session, .admin-row, .preview-card, .notice {
    border: 1px solid var(--hi-line); background: var(--hi-surface); border-radius: var(--hi-radius);
  }
  .item { padding: 9px; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .item .details, .admin-row .details, .session .details { flex: 1; min-width: min(100%, 8rem); display: grid; gap: 3px; }
  .item .primary-details { display: flex; gap: 10px; align-items: center; flex: 1 1 min(16rem,100%); }
  .item .actions { margin-inline-start: auto; }
  .item strong, .details strong { font-weight: 650; overflow-wrap: anywhere; }
  .item .product-icon { background: var(--hi-chip); }
  .item.needed .product-icon { background: color-mix(in srgb, var(--hi-needed) 12%, transparent); }
  .muted, .meta { color: var(--hi-muted); font-size: .85rem; line-height: 1.35; }
  .meta { display: flex; gap: 5px 10px; flex-wrap: wrap; }
  .status-line { display: flex; align-items: center; gap: 5px; font-size: .85rem; }
  .status-icon { --mdc-icon-size: 16px; }
  .note { white-space: pre-wrap; font-size: .9rem; }
  .qty { display: flex; align-items: center; justify-content: center; font-variant-numeric: tabular-nums; }
  .qty .action { min-width: 44px; }
  .qty-output { min-width: 22px; text-align: center; }
  .session { padding: 9px 12px; }
  .session > ha-icon { color: var(--hi-shopping); }
  .empty { color: var(--hi-muted); padding: 16px 5px; }
  .notice { padding: 9px 12px; display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .error { border-color: var(--error-color, #b33030); }
  .progress { display: grid; gap: 5px; }
  progress { appearance: none; width: 100%; height: 7px; accent-color: var(--hi-needed); border: 0; }
  progress::-webkit-progress-bar { background: var(--hi-chip); border-radius: 20px; }
  progress::-webkit-progress-value { background: var(--hi-needed); border-radius: 20px; }
  .overlay { position: relative; }
  dialog {
    max-width: min(100vw - 22px, 58rem); width: min(100vw - 22px, 40rem);
    max-height: min(90vh, 900px); color: var(--primary-text-color);
    background: var(--hi-surface); border: 1px solid var(--hi-line); border-radius: var(--hi-radius);
    padding: 0; box-shadow: 0 18px 60px #0005; overflow: auto;
    color-scheme: light dark;
  }
  dialog.wide { width: min(100vw - 22px, 58rem); }
  dialog::backdrop { background: rgba(0,0,0,.44); }
  .dialog-head { padding: 10px 14px; border-bottom: 1px solid var(--hi-line); background: var(--hi-surface); position: sticky; top: 0; z-index: 1; }
  .dialog-content { padding: clamp(12px, 3vw, 19px); }
  .dialog-content > :first-child:empty { display: none; }
  .dialog-error:empty { display: none; }
  .admin-menu { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%, 10rem),1fr)); gap: 6px; }
  .admin-menu .action { justify-content: flex-start; }
  .dialog-content > button[hidden] { display: none; }
  .mdi-results { max-height: min(54dvh, 420px); overflow-y: auto; overscroll-behavior: contain; padding: 2px; }
  .mdi-grid { display: grid; gap: 4px; }
  :host([data-theme]) .mdi-grid .action {
    width: 100%; justify-content: flex-start; gap: 14px;
    min-height: 48px; padding: 8px 12px; border-radius: 0;
    border-block-end-color: var(--hi-line); text-align: start; overflow-wrap: anywhere;
  }
  .mdi-grid .action ha-icon { --mdc-icon-size: 24px; flex: none; }
  .mdi-grid .action[aria-pressed="true"] { background: var(--hi-chip); }
  .catalog-name { display: flex; align-items: center; gap: 8px; }
  .catalog-icon {
    display: grid; place-items: center; width: 30px; height: 30px; flex: none;
    border-radius: 50%; background: var(--hi-chip); color: var(--hi-shopping);
    --mdc-icon-size: 19px;
  }
  .admin-row .details:has(.catalog-name) > .meta { margin-inline-start: 38px; }
  .admin-row { display: flex; align-items: center; flex-wrap: wrap; justify-content: space-between; gap: 6px; padding: 7px 10px; }
  .field { display: grid; gap: 4px; min-width: 0; }
  .field span, legend { font-size: .87rem; font-weight: 620; }
  .field :is(input, select, textarea) {
    background: var(--hi-surface); color: var(--primary-text-color); border: 1px solid var(--hi-line);
    border-radius: 9px; min-height: 44px; padding: 8px 9px; width: 100%; font: inherit; color-scheme: inherit;
  }
  .field textarea { min-height: 76px; resize: vertical; }
  .field input[type="color"] { padding: 4px; }
  .field input[type="file"] { padding: 6px; }
  fieldset { display: grid; gap: 7px; padding: 7px 10px; margin: 0; border: 1px solid var(--hi-line); border-radius: 12px; min-width: 0; }
  .check { display: flex; align-items: center; gap: 8px; min-height: 44px; padding: 0 3px; }
  .check input { width: 19px; height: 19px; margin: 0; accent-color: var(--primary-color, #3683b6); flex-shrink: 0; }
  .choices { display: grid; gap: 1px; max-height: 16rem; overflow: auto; }
  .columns { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%, 12rem),1fr)); gap: 10px; }
  .schedule { border-collapse: collapse; width: 100%; }
  .schedule th, .schedule td { text-align: start; padding: 4px 3px; border-bottom: 1px solid var(--hi-line); font-size: .84rem; }
  .schedule .field span { position: absolute; clip-path: inset(100%); width: 1px; height: 1px; overflow: hidden; }
  .schedule input[type="checkbox"] { width: 19px; height: 19px; }
  .schedule input[type="text"] { min-width: 4.25em; }
  .schedule .time-pair, .schedule .day-title { display: flex; gap: 4px; align-items: center; }
  .schedule .time-pair { margin: 1px 0; }
  .schedule .time-pair .field { flex: 1; }
  .schedule .compact { min-width: 35px; min-height: 44px; padding: 4px; }
  .preview-card { padding: 11px; display: grid; gap: 8px; }
  .directory-list { align-items: start; }
  .hours { display: grid; gap: 3px; margin: 7px 0; }
  .hours div { display: grid; grid-template-columns: 1fr 1fr; gap: 3px; }
  .hours dd { margin: 0; }
  .map { display: block; width: 100%; height: auto; border-radius: 10px; background: var(--hi-chip); }
  .summary { margin: 0; padding-inline-start: 1.2rem; }
  .summary li { padding-block: 3px; }
  .small-text { font-size: .8rem; }
  .link { word-break: break-word; }
  [hidden] { display: none !important; }
  @media (max-width: 400px) {
    .top .actions .primary { flex: 1; }
    .top .actions { flex: 1 0 100%; }
    .tabs button { padding-inline: 2px; }
    .schedule th, .schedule td { padding-inline: 1px; }
    .schedule .field input { padding-inline: 3px; }
  }
  :host([data-theme="bubble"]) {
    --hi-radius: 28px;
    --hi-chip: color-mix(in srgb, var(--hi-shopping) 9%, var(--hi-surface));
  }
  :host([data-theme="bubble"]) :is(.action, .link, .tabs, .tabs button) {
    border-radius: 999px;
  }
  :host([data-theme="bubble"]) :is(.brand-icon, .product-icon) {
    border-radius: 50%;
  }
  :host([data-theme="bubble"]) :is(.item, .session) {
    background: var(--hi-chip);
    border-color: transparent;
  }
  :host([data-theme="mushroom"]) {
    --hi-radius: 14px;
  }
  :host([data-theme="mushroom"]) :is(.item, .session, .preview-card) {
    background: var(--hi-surface);
    border: 1px solid var(--hi-line);
  }
  :host([data-theme="mushroom"]) :is(.brand-icon, .product-icon) {
    border-radius: 50%;
  }
  :host([data-theme="mushroom"]) .item.needed .product-icon {
    background: color-mix(in srgb, var(--hi-needed) 18%, var(--hi-surface));
    color: var(--hi-needed);
  }
  :host([data-theme="mushroom"]) .item.purchased .product-icon {
    background: color-mix(in srgb, var(--hi-purchased) 18%, var(--hi-surface));
    color: var(--hi-purchased);
  }
  :host([data-theme="bubble"]) {
    --hi-radius: 24px;
    --hi-chip: var(--secondary-background-color, #f0f1f3);
    --hi-accent: var(--accent-color, #c24575);
    --hi-row: color-mix(in srgb, var(--primary-text-color, #202126) 9%, var(--hi-surface));
    font-family: var(--primary-font-family, Roboto, "Segoe UI", system-ui, sans-serif);
  }
  :host([data-theme="bubble"]) ha-card {
    --ha-card-border-width: 0px;
    --ha-card-box-shadow: none;
    background: transparent;
  }
  :host([data-theme="bubble"]) .card { gap: 12px; }
  :host([data-theme="bubble"]) .top { align-items: center; }
  :host([data-theme="bubble"]) .brand { color: var(--hi-accent); }
  :host([data-theme="bubble"]) .brand-icon { background: transparent; width: 32px; }
  :host([data-theme="bubble"]) .brand-icon ha-icon { color: inherit; }
  :host([data-theme="bubble"]) .group { gap: 7px; }
  :host([data-theme="bubble"]) .group-title { padding: 8px 5px; color: var(--hi-muted); }
  :host([data-theme="bubble"]) .group-title::after {
    content: ""; flex: 1; border-top: 1px solid var(--hi-line); margin-inline-start: 8px;
  }
  :host([data-theme="bubble"]) .item {
    background: var(--hi-row); border: 0; gap: 4px 8px; min-height: 56px;
    padding: 5px 7px; border-radius: 29px;
  }
  :host([data-theme="bubble"]) .item .primary-details { flex: 1 1 10rem; }
  :host([data-theme="bubble"]) .item .details { min-width: 0; gap: 2px; }
  :host([data-theme="bubble"]) .item h3 { overflow-wrap: anywhere; }
  :host([data-theme="bubble"]) .item .product-icon {
    width: 38px; height: 38px;
    background: color-mix(in srgb, var(--primary-text-color, #202126) 7%, var(--hi-row));
    color: var(--hi-muted);
  }
  :host([data-theme="bubble"]) .item.needed .product-icon { color: var(--hi-needed); }
  :host([data-theme="bubble"]) .item .actions { gap: 2px; }
  :host([data-theme="bubble"]) .item .action.request { background: var(--hi-surface); }
  [data-product-hold] { user-select: none; -webkit-touch-callout: none; }
  .street-map { display: block; width: 100%; height: 260px; border: 0; border-radius: 12px; }
  .store-fit { color: var(--hi-purchased); }
  .list-shortcut {
    display: flex; align-items: center; gap: 10px; text-align: start; width: 100%;
    border: 0; border-radius: 28px; padding: 6px 12px 6px 7px;
    font: inherit; color: inherit; background: var(--hi-row); cursor: pointer;
  }
  .list-shortcut .details { display: grid; gap: 2px; flex: 1; }
  .list-shortcut .product-icon { color: var(--hi-purchased); width: 38px; height: 38px; }
  .list-shortcut:focus-visible { outline: 2px solid var(--hi-shopping); outline-offset: 2px; }
`;
