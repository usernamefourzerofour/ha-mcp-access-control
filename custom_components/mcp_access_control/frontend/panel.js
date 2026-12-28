/*
 * The page in the sidebar: what an AI may see and do, for each user it can sign in as.
 * All data goes through the admin-only websocket commands of the integration.
 */

const LEVELS = {
  none: ["Hidden", "mdi:eye-off-outline"],
  read: ["Read only", "mdi:eye-outline"],
  write: ["Read and write", "mdi:pencil-outline"],
};

// Name, icon, what it contains, and what each level lets an AI do.
const AREAS = {
  lists: ["Lists", "mdi:format-list-checks", "To-do and shopping lists", "See the items", "See, add, complete, change and remove items"],
  calendars: ["Calendars", "mdi:calendar", "All calendars", "See events", "See and create events"],
  devices: ["Lights, plugs and climate", "mdi:lightbulb-outline", "Also fans, blinds, vacuum cleaners and mowers", "See their state", "See, turn on and off, and adjust them"],
  media: ["Media players", "mdi:speaker", "Speakers and TVs", "See what is playing", "See, play, pause and change the volume"],
  security: ["Locks, alarm and gates", "mdi:lock-outline", "Also valves, sirens, and doors or covers of an unknown type", "See their state", "Can unlock doors, open gates and turn off the alarm"],
  automations: ["Automations, scripts and scenes", "mdi:robot-outline", "What they contain and when they ran", "See them, but not run them", "See, run, create and edit them"],
  helpers: ["Helpers", "mdi:tools", "Toggles, numbers, texts, dropdowns, dates, buttons, counters, timers and schedules", "See their value and how they are set up", "See, change, create and edit them"],
  other: ["Sensors and everything else", "mdi:gauge", "Also where people are, cameras and settings of devices", "See their state"],
  system: ["Logs, problems and history", "mdi:text-box-search-outline", "Also integrations, devices and energy. Logs can mention things that are hidden", "See them"],
};

const WARNINGS = {
  security: ["Let the AI open your home?", "An AI signed in as this user can unlock doors, open gates and turn off the alarm. It can misunderstand you, or be tricked by text that it reads, such as an email."],
  automations: ["Let the AI run and edit automations?", "An automation or script can do anything in your home, also with things that are hidden here, such as unlocking a door. An AI that can write them can get around the other choices on this page. Consider a time limit."],
  helpers: ["Let the AI change and create helpers?", "Your automations can react to a helper, also with things that are hidden here. A toggle for holidays can turn off the alarm, for example."],
};

const TOOLSET_WARNING = (name) => [`Let the AI change things in ${name}?`, "An AI can misunderstand you, or be tricked by text that it reads, such as an email. Settings of the integration itself still apply."];

const MAX_FOUND = 20;

const STYLE = `
  :host {
    --top: var(--safe-area-inset-top, 0px); --right: var(--safe-area-inset-right, 0px); --bottom: var(--safe-area-inset-bottom, 0px);
    display: block; height: 100vh; height: 100dvh;
    background: var(--primary-background-color, #fafafa); color: var(--primary-text-color, #212121);
    font-family: var(--ha-font-family-body, Roboto, sans-serif); font-size: 15px; line-height: 1.45;
    --line: var(--divider-color, #e0e0e0); --soft: var(--secondary-background-color, #f0f0f0); --muted: var(--secondary-text-color, #727272);
    --accent: var(--primary-color, #03a9f4); --card: var(--card-background-color, #fff);
    --tint: color-mix(in srgb, var(--accent) 14%, transparent);
  }
  * { box-sizing: border-box; }
  h2, p { margin: 0; }
  h2 { font-size: 18px; font-weight: 500; }
  .app { display: flex; flex-direction: column; height: 100%; }
  .toolbar {
    display: flex; align-items: center; gap: 4px; flex: none;
    height: calc(var(--header-height, 56px) + var(--top)); padding: var(--top) calc(8px + var(--right)) 0 8px;
    background: var(--app-header-background-color, var(--accent)); color: var(--app-header-text-color, #fff); border-bottom: var(--app-header-border-bottom, none);
  }
  .toolbar .title { font-size: 20px; padding: 0 8px; flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  main { flex: 1; min-height: 0; overflow-y: auto; padding-right: var(--right); }
  .narrow main { padding-left: var(--safe-area-inset-left, 0px); }
  .page { max-width: 1080px; margin: 0 auto; padding: 24px; display: grid; gap: 20px; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); align-items: start; }
  .narrow .page { padding: 16px 12px calc(24px + var(--bottom)); gap: 16px; grid-template-columns: minmax(0, 1fr); }
  .side { display: grid; gap: inherit; }
  .notices { grid-column: 1 / -1; display: grid; gap: 8px; }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: var(--ha-card-border-radius, 12px); overflow: hidden; min-width: 0; }
  .card > header { padding: 14px 18px; }
  .card .body { padding: 0 18px 18px; display: grid; gap: 12px; }
  .muted { color: var(--muted); }
  .small { font-size: 13px; }
  button {
    font: inherit; color: var(--primary-text-color); cursor: pointer; border: 1px solid var(--line); border-radius: 20px; background: transparent;
    min-height: 40px; padding: 0 16px; display: inline-flex; align-items: center; justify-content: center; gap: 8px; --mdc-icon-size: 20px;
  }
  button:focus-visible, select:focus-visible, input:focus-visible, textarea:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
  button.primary { background: var(--accent); border-color: var(--accent); color: var(--text-primary-color, #fff); }
  button.danger { background: var(--error-color, #db4437); border-color: var(--error-color, #db4437); color: #fff; }
  button:disabled { opacity: .5; cursor: default; }
  .row { display: flex; align-items: center; gap: 14px; min-height: 64px; padding: 10px 18px; border-top: 1px solid var(--line); --mdc-icon-size: 22px; }
  .row > .text { flex: 1; min-width: 0; }
  .row > ha-icon { color: var(--muted); flex: none; }
  .narrow .row { flex-wrap: wrap; }
  .narrow .row > .text { flex: 1 1 60%; }
  .narrow .row > .segments { margin-left: 36px; }
  .link { border: 0; min-height: 32px; padding: 0 8px; margin: 2px 0 0 -8px; color: var(--accent); font-size: 13px; gap: 4px; }
  .tools { padding: 0 18px 14px 54px; display: grid; gap: 6px; }
  .tools h3 { margin: 6px 0 0; font-size: 13px; font-weight: 500; }
  .tools ul { list-style: none; margin: 0; padding: 0; display: grid; gap: 4px; }
  .tools label { display: flex; gap: 12px; padding: 4px 0; cursor: pointer; }
  .tools label > div { flex: 1; min-width: 0; }
  .tools input { flex: none; width: 22px; height: 22px; min-height: 0; margin: 0; padding: 0; accent-color: var(--accent); }
  .segments { display: inline-flex; border: 1px solid var(--line); border-radius: 20px; overflow: hidden; flex: none; }
  .segments button { border: 0; border-radius: 0; min-width: 44px; min-height: 40px; padding: 0; color: var(--muted); }
  .segments button + button { border-left: 1px solid var(--line); }
  .segments button:disabled { opacity: .3; }
  .segments button[aria-pressed="true"] { background: var(--tint); color: var(--primary-text-color); }
  .segments.risky button[aria-pressed="true"] { background: color-mix(in srgb, var(--error-color, #db4437) 18%, transparent); color: var(--error-color, #db4437); }
  .risk { color: var(--error-color, #db4437); }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 16px; --mdc-icon-size: 18px; }
  .legend span { display: inline-flex; align-items: center; gap: 6px; }
  .notice { padding: 10px 16px; border-radius: 12px; background: color-mix(in srgb, var(--warning-color, #ffa600) 18%, transparent); }
  select, input, textarea { width: 100%; font: inherit; font-size: 16px; color: var(--primary-text-color); min-height: 44px; padding: 8px 12px; background: var(--input-fill-color, var(--soft)); border: 1px solid var(--line); border-radius: 8px; }
  textarea { resize: vertical; min-height: 140px; }
  .code { font-family: var(--code-font-family, monospace); font-size: 13px; overflow-wrap: anywhere; }
  .end { display: flex; gap: 8px; justify-content: flex-end; align-items: center; }
  .empty { padding: 48px 18px; text-align: center; color: var(--muted); display: grid; gap: 12px; justify-items: center; }
  dialog { width: min(480px, calc(100vw - 24px)); padding: 22px; border: 0; border-radius: 20px; color: inherit; background: var(--card); }
  dialog::backdrop { background: rgba(0, 0, 0, .45); }
  dialog[open] { display: grid; gap: 16px; }
  .field { display: grid; gap: 6px; font-size: 14px; font-weight: 500; }
  .field[hidden] { display: none; }
  .text .link { display: flex; text-align: left; }
  .toast { position: fixed; pointer-events: none; left: 50%; bottom: calc(24px + var(--bottom)); transform: translateX(-50%); padding: 12px 20px; border-radius: 10px; background: var(--primary-text-color); color: var(--card); }
`;

function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === "className") el.className = value;
    else if (key === "value" || key === "disabled") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(3)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

// The descriptions are written for an AI and can be long. The first sentence says what it does.
const DURATIONS = [[15, "15 minutes"], [60, "1 hour"], [240, "4 hours"], [1440, "1 day"], [10080, "1 week"], [43200, "30 days"]];

const firstSentence = (text) => {
  const first = text.trim().split(/(?<=[.!?])\s/)[0];
  return first.length > 200 ? `${first.slice(0, 199).trimEnd()}…` : first;
};

const icon = (name) => h("ha-icon", { icon: name, "aria-hidden": "true" });

function card(title, sub, ...children) {
  return h("section", { className: "card" }, h("header", {}, h("h2", {}, title), h("p", { className: "muted small" }, sub)), ...children);
}

class McpAccessControlPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._user = null;
    this._draft = null; // instructions that are not saved yet
    this._shown = new Set(); // the integrations whose tools are listed
    this._search = ""; // the text to find an action by
    this._error = "";
    this._refresh = () => { if (!document.hidden) this._load(); };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._app) {
      this._build();
      this._load();
    }
    this._menu.hass = hass;
  }

  set narrow(narrow) {
    this._narrow = Boolean(narrow);
    if (!this._app) return;
    this._menu.narrow = this._narrow;
    this._app.classList.toggle("narrow", this._narrow);
  }

  // The settings of the MCP server are changed on another page.
  connectedCallback() {
    document.addEventListener("visibilitychange", this._refresh);
    if (this._app) this._load();
  }

  disconnectedCallback() {
    clearTimeout(this._timer);
    document.removeEventListener("visibilitychange", this._refresh);
  }

  _ws(type, data = {}) {
    return this._hass.callWS({ type: `mcp_access_control/${type}`, ...data });
  }

  _build() {
    this._menu = h("ha-menu-button");
    this._menu.narrow = this._narrow;
    this._main = h("main");
    this._app = h("div", { className: this._narrow ? "app narrow" : "app" }, h("div", { className: "toolbar" }, this._menu, h("div", { className: "title" }, "MCP access control")), this._main);
    this.shadowRoot.append(h("style", {}, STYLE), this._app);
    this._render();
  }

  async _load(always) {
    try {
      this._data = await this._ws("get");
      this._error = "";
    } catch (err) {
      this._error = err.message || "Could not load the page.";
    }
    // Do not take the text field away from someone who is writing in it.
    if (always || !["TEXTAREA", "INPUT"].includes(this.shadowRoot.activeElement?.tagName) || this.shadowRoot.activeElement.type === "checkbox") this._render();
  }

  _toast(text) {
    this.shadowRoot.querySelector(".toast")?.remove();
    const toast = h("div", { className: "toast", role: "status" }, text);
    this.shadowRoot.append(toast);
    setTimeout(() => toast.remove(), 4000);
  }

  _confirm([title, text], yes = "Allow it") {
    return new Promise((resolve) => {
      const dialog = h(
        "dialog",
        { "aria-label": title, onClose: () => { dialog.remove(); resolve(dialog.returnValue === "yes"); } },
        h("h2", {}, title),
        h("p", {}, text),
        h("div", { className: "end" }, h("button", { type: "button", onClick: () => dialog.close("no") }, "Cancel"), h("button", { type: "button", className: "danger", onClick: () => dialog.close("yes") }, yes)),
      );
      this.shadowRoot.append(dialog);
      dialog.showModal();
    });
  }

  async _setLevel(user, area, level) {
    const levels = this._data.access[user];
    if (levels[area] === level) return;
    if (level === "write" && WARNINGS[area] && !(await this._confirm(WARNINGS[area]))) return;
    try {
      await this._ws("set_access", { user, area, level });
    } catch (err) {
      this._toast(`Not saved: ${err.message}`);
    }
    await this._load();
    this.shadowRoot.querySelector(`[data-area="${area}"] [data-level="${level}"]`)?.focus();
  }

  async _setToolset(user, set, level) {
    if ((this._data.toolset_access[user][set.id] || "none") === level) return;
    if (level === "write" && set.writes.length && !(await this._confirm(TOOLSET_WARNING(set.name)))) return;
    try {
      await this._ws("set_toolset", { user, toolset: set.id, level });
    } catch (err) {
      this._toast(`Not saved: ${err.message}`);
    }
    await this._load();
    [...this.shadowRoot.querySelectorAll("[data-toolset]")].find((row) => row.dataset.toolset === set.id)?.querySelector(`[data-level="${level}"]`)?.focus();
  }

  async _setTool(user, set, name, allowed, changes) {
    const warning = [`Let the AI use ${name}?`, TOOLSET_WARNING(set.name)[1]];
    if (!allowed || !changes || (await this._confirm(warning))) {
      try {
        await this._ws("set_tool", { user, toolset: set.id, tool: name, allowed });
      } catch (err) {
        this._toast(`Not saved: ${err.message}`);
      }
    }
    await this._load(true);
    [...this.shadowRoot.querySelectorAll("[data-tool]")].find((box) => box.dataset.tool === name)?.focus();
  }

  // Show it when the time is up, also if nothing else happens on the page.
  _awaitLimit() {
    clearTimeout(this._timer);
    const ends = Object.values(this._data.limits).flatMap((kinds) => Object.values(kinds)).flatMap((limits) => Object.values(limits)).map((limit) => limit.until * 1000);
    if (!ends.length) return;
    const wait = Math.max(1000, Math.min(...ends) - Date.now() + 1000);
    this._timer = setTimeout(() => this._load(), Math.min(wait, 3600000));
  }

  _time(until) {
    const { language, time_format: format } = this._hass.locale || {};
    const hour12 = format === "12" ? true : format === "24" ? false : undefined;
    const date = new Date(until * 1000);
    const day = date.toDateString() === new Date().toDateString() ? {} : { weekday: "short", day: "numeric", month: "short" };
    return date.toLocaleString(format === "system" ? undefined : language, { ...day, hour: "numeric", minute: "2-digit", hour12 });
  }

  // The line below what the user has access to: how long it lasts.
  _limitButton(user, kind, key, name, level, canRead) {
    if (level === "none") return null;
    const limit = this._data.limits[user.id][kind][key];
    const text = limit ? `Until ${this._time(limit.until)}, then ${limit.then === "read" ? "read only" : "hidden"}` : "No time limit";
    return h("button", { type: "button", className: "link", "data-limit": `${kind}/${key}`, "aria-label": `${name}: ${text}. Change how long`, onClick: () => this._limitDialog(user, kind, key, name, level, limit, canRead) }, icon(limit ? "mdi:timer-sand" : "mdi:infinity"), text);
  }

  _limitDialog(user, kind, key, name, level, limit, canRead) {
    const minutes = h("select", {}, h("option", { value: "" }, "No time limit"), DURATIONS.map(([value, label]) => h("option", { value: String(value) }, label)));
    // Tools that were chosen one by one may be fewer than those that only read.
    const both = level === "write" && canRead;
    const then = h("select", {}, h("option", { value: "none" }, "Hidden"), both ? h("option", { value: "read" }, "Read only") : null);
    then.value = both && limit?.then === "read" ? "read" : "none";
    const after = h("label", { className: "field" }, "Afterwards", then);
    const save = async () => {
      dialog.close();
      try {
        await this._ws("set_limit", { user: user.id, kind, key, minutes: minutes.value ? Number(minutes.value) : null, then: minutes.value ? then.value : "none" });
      } catch (err) {
        this._toast(`Not saved: ${err.message}`);
      }
      await this._load();
      [...this.shadowRoot.querySelectorAll("[data-limit]")].find((el) => el.dataset.limit === `${kind}/${key}`)?.focus();
    };
    const ok = h("button", { type: "button", className: "primary", onClick: save }, "Save");
    if (limit) minutes.prepend(h("option", { value: "now" }, `Now: until ${this._time(limit.until)}`));
    minutes.value = limit ? "now" : "60";
    const show = () => {
      after.hidden = !minutes.value;
      ok.disabled = then.disabled = minutes.value === "now";
    };
    minutes.addEventListener("change", show);
    const dialog = h(
      "dialog",
      { "aria-label": `How long: ${name}`, onClose: () => dialog.remove() },
      h("h2", {}, name),
      h("p", { className: "muted small" }, `${LEVELS[level]?.[0] || "The chosen tools"} for ${user.name}. The time starts when you save.`),
      h("label", { className: "field" }, "How long", minutes),
      after,
      h("div", { className: "end" }, h("button", { type: "button", onClick: () => dialog.close() }, "Cancel"), ok),
    );
    show();
    this.shadowRoot.append(dialog);
    dialog.showModal();
  }

  async _setAction(user, item, allowed) {
    const warning = [`Let the AI run ${item.action}?`, "This action can change something. An AI can misunderstand you, or be tricked by text that it reads, such as an email."];
    if (allowed && !item.only_returns_data && !(await this._confirm(warning))) return;
    try {
      await this._ws("set_action", { user, action: item.action, allowed });
    } catch (err) {
      this._toast(`Not saved: ${err.message}`);
    }
    await this._load();
    const next = this.shadowRoot.querySelector(`[data-action="${item.action}"] button`) || this.shadowRoot.querySelector("input");
    next?.focus();
  }

  async _saveInstructions() {
    const text = this._draft;
    try {
      await this._ws("set_instructions", { instructions: text });
      if (this._draft === text) this._draft = null;
      this._toast("Saved");
    } catch (err) {
      this._toast(`Not saved: ${err.message}`);
    }
    await this._load();
  }

  _render() {
    if (!this._data || this._error) {
      this._main.replaceChildren(h("div", { className: "empty" }, this._error || "Loading…", this._error ? h("button", { onClick: () => this._load() }, "Try again") : null));
      return;
    }
    this._awaitLimit();
    const top = this._main.scrollTop;
    this._main.replaceChildren(h("div", { className: "page" }, this._notices(), h("div", { className: "side" }, this._accessCard(), this._toolsetsCard(), this._actionsCard()), h("div", { className: "side" }, this._addressCard(), this._changesCard(), this._instructionsCard())));
    this._main.scrollTop = top;
  }

  _notices() {
    const s = this._data.server;
    const place = "Settings → Devices & services → Model Context Protocol → ⚙️";
    const texts = [];
    if (!s.installed) texts.push("Add the integration Model Context Protocol Server first. Without it, no AI can connect.");
    else {
      if (!s.selected) texts.push(`The AI does not get these tools yet. Select ha-mcp-access-control under ${place}.`);
      if (s.everything) texts.push(`“Expose all AI tools” is on, so an AI can do more than you choose here. Turn it off under ${place} and select the tools one by one.`);
      if (s.bypasses.length) texts.push(`${s.bypasses.join(", ")} ${s.bypasses.length > 1 ? "are" : "is"} also selected and can give an AI more than you choose here. Remove ${s.bypasses.length > 1 ? "them" : "it"} under ${place}.`);
      for (const set of s.everything ? [] : s.direct) {
        const given = Object.values(this._data.toolset_access).some((sets) => sets[set.id]);
        if (set.requires_admin) texts.push(`${set.name} is also selected in the MCP server and requires an administrator, so users who are not administrators get no tools at all. Remove it under ${place} and give access to it here instead.`);
        else if (given) texts.push(`${set.name} is also selected in the MCP server, so what you choose here has no effect yet: only its own settings apply. When the access here is right for every user, remove it under ${place}.`);
        else texts.push(`${set.name} is also selected in the MCP server, so every user can get its tools, although it is hidden here. Only its own settings apply. Remove it under ${place} and give access to it here instead.`);
      }
      if (s.require_admin) texts.push(`Only administrators can connect. Turn off “Require an administrator account” under ${place} to let the other users in.`);
      if (s.read_only) texts.push(`“Read-only” is on, so “Read and write” has no effect. Turn it off under ${place}.`);
    }
    return texts.length ? h("div", { className: "notices" }, texts.map((text) => h("div", { className: "notice" }, text))) : null;
  }

  _accessCard() {
    const { users, access, areas } = this._data;
    const open = (u) => this._data.allowed_actions[u.id].length || Object.keys(this._data.toolset_access[u.id]).length || Object.values(access[u.id]).some((level) => level !== "none");
    const user = users.find((u) => u.id === this._user) || users.find((u) => !u.admin && open(u)) || users.find(open) || users[0];
    this._user = user.id;
    const select = h(
      "select",
      { "aria-label": "User", onChange: () => { this._user = select.value; this._render(); } },
      users.map((u) => h("option", { value: u.id }, u.admin ? `${u.name} (administrator)` : u.name)),
    );
    select.value = user.id;
    return card(
      "Access per user",
      "What an AI can do when it is signed in as this user. New users start with everything hidden.",
      h("div", { className: "body" }, select, h("div", { className: "legend muted small" }, Object.values(LEVELS).map(([label, name]) => h("span", {}, icon(name), label)))),
      areas.map((area) => this._areaRow(user, area, access[user.id][area.id])),
    );
  }

  _areaRow(user, area, level) {
    const [name, image, contains, read, write] = AREAS[area.id];
    const risky = area.id === "security" && level === "write";
    return h(
      "div",
      { className: "row", "data-area": area.id },
      icon(image),
      h(
        "div",
        { className: "text" },
        h("div", {}, name),
        h("div", { className: "muted small" }, contains),
        h("div", { className: risky ? "small risk" : "small" }, { none: "Hidden", read, write }[level]),
        this._limitButton(user, "area", area.id, name, level, true),
      ),
      h(
        "div",
        { className: risky ? "segments risky" : "segments", role: "group", "aria-label": `${name}: access for ${user.name}` },
        Object.entries(LEVELS).map(([key, [label, picture]]) => {
          const possible = area.levels.includes(key);
          const title = possible ? label : "This can only be read";
          return h("button", { type: "button", "data-level": key, title, "aria-label": title, "aria-pressed": String(level === key), disabled: !possible, onClick: () => this._setLevel(user.id, area.id, key) }, icon(picture));
        }),
      ),
    );
  }

  _toolsetsCard() {
    const { toolsets, toolset_access: access, users } = this._data;
    const user = users.find((u) => u.id === this._user);
    return card(
      "Tools of other integrations",
      "What an AI can do with them as this user. An integration can have its own settings, which still apply and can leave tools out.",
      toolsets.length ? toolsets.map((set) => this._toolsetRow(user, set, access[user.id][set.id] || "none")) : h("div", { className: "row muted small" }, "No other integration offers tools."),
    );
  }

  _toolsetRow(user, set, level) {
    const count = (n) => `${n} ${n === 1 ? "tool" : "tools"}`;
    const all = set.reads.length + set.writes.length;
    const chosen = Array.isArray(level) ? [...set.reads, ...set.writes].filter((tool) => level.includes(tool.name)).length : 0;
    const text = Array.isArray(level) ? `Can use ${chosen} of ${count(all)}, chosen one by one` : { none: "Hidden", read: `Can use the ${count(set.reads.length)} that only read`, write: `Can use all ${count(all)}` }[level];
    const possible = { none: true, read: set.available && set.reads.length > 0, write: set.available && set.writes.length > 0 };
    const shown = set.available && all > 0 && this._shown.has(set.id);
    const row = h(
      "div",
      { className: "row", "data-toolset": set.id },
      icon("mdi:puzzle-outline"),
      h(
        "div",
        { className: "text" },
        h("div", {}, set.name),
        h("div", { className: "muted small" }, set.available ? `${set.reads.length} read, ${set.writes.length} can change something` : "Not available right now"),
        set.available ? h("div", { className: "small" }, text) : null,
        this._limitButton(user, "toolset", set.id, set.name, level, set.reads.length > 0),
        set.available && all ? h("button", { type: "button", className: "link", "data-show": "", "aria-expanded": String(shown), "aria-label": `${shown ? "Hide" : "Show"} the tools of ${set.name}`, onClick: () => this._showTools(set) }, shown ? "Hide tools" : "Show and choose tools", icon(shown ? "mdi:chevron-up" : "mdi:chevron-down")) : null,
      ),
      h(
        "div",
        { className: "segments", role: "group", "aria-label": `${set.name}: access for ${user.name}` },
        Object.entries(LEVELS).map(([key, [label, picture]]) => {
          const title = possible[key] ? label : !set.available ? "Not available right now" : key === "read" ? "None of these tools only read" : "These tools only read";
          return h("button", { type: "button", "data-level": key, title, "aria-label": title, "aria-pressed": String(level === key), disabled: !possible[key] && level !== key, onClick: () => this._setToolset(user.id, set, key) }, icon(picture));
        }),
      ),
    );
    return shown ? [row, this._toolList(user, set, level)] : row;
  }

  _showTools(set) {
    if (!this._shown.delete(set.id)) this._shown.add(set.id);
    this._render();
    [...this.shadowRoot.querySelectorAll("[data-toolset]")].find((row) => row.dataset.toolset === set.id)?.querySelector("[data-show]")?.focus();
  }

  _toolList(user, set, level) {
    const chosen = Array.isArray(level) ? level : null;
    const known = [...set.reads, ...set.writes].map((tool) => tool.name);
    const gone = (chosen || []).filter((name) => !known.includes(name)).map((name) => ({ name, description: "" }));
    const group = (title, tools, byLevel, changes) =>
      tools.length
        ? [
            h("h3", {}, title),
            h("ul", {}, tools.map((tool) => {
              const on = chosen ? chosen.includes(tool.name) : byLevel;
              const box = h("input", { type: "checkbox", "data-tool": tool.name, onChange: () => this._setTool(user.id, set, tool.name, box.checked, changes) });
              box.checked = on;
              return h("li", {}, h("label", {}, box, h("div", {}, h("div", { className: "code" }, tool.name), h("div", { className: "muted small" }, firstSentence(tool.description)))));
            })),
          ]
        : null;
    return h(
      "div",
      { className: "tools", role: "group", "aria-label": `Tools of ${set.name} for ${user.name}` },
      group("Only read", set.reads, level !== "none", false),
      group("Can change something", set.writes, level === "write", true),
      group("Not offered right now", gone, true, false),
      chosen ? h("p", { className: "muted small" }, "Tools that an update adds later are hidden until you tick them. Hidden, Read only or Read and write above replaces your choice.") : null,
    );
  }

  _changesCard() {
    const { changes, users } = this._data;
    if (!changes.length) return null;
    const undo = async (change) => {
      const text = change.created ? "It will be deleted." : "It goes back to what it was before.";
      if (!(await this._confirm([`Undo the change to ${change.name}?`, text], "Undo"))) return;
      try {
        await this._ws("undo", { change: change.id });
        this._toast("Undone");
      } catch (err) {
        this._toast(`Not undone: ${err.message}`);
      }
      await this._load();
    };
    return card(
      "Changes by an AI",
      "Automations, scripts, scenes and helpers that an AI created or edited. The last 50 are kept.",
      changes.map((change) =>
        h(
          "div",
          { className: "row", "data-change": change.id },
          h("div", { className: "text" },
            h("div", {}, change.name),
            h("div", { className: "muted small" }, `${change.created ? "Created" : "Edited"} ${["automation", "script", "scene"].includes(change.kind) ? change.kind : "helper"} · ${users.find((user) => user.id === change.user)?.name || "Unknown user"} · ${this._time(change.time)}`),
          ),
          h("button", { type: "button", "aria-label": `Undo the change to ${change.name}`, onClick: () => undo(change) }, "Undo"),
        ),
      ),
    );
  }

  _actionsCard() {
    const { actions, allowed_actions: allowed } = this._data;
    const user = this._user;
    // One that was chosen earlier may belong to an integration that is not loaded now.
    const chosen = allowed[user].map((action) => actions.find((a) => a.action === action) || { action, name: action, description: "Not available right now", only_returns_data: true });
    const found = h("div");
    const show = () => {
      const words = this._search.toLowerCase().split(/\s+/).filter(Boolean);
      const hits = words.length ? actions.filter((a) => !allowed[user].includes(a.action) && words.every((word) => `${a.action} ${a.name}`.toLowerCase().includes(word))) : [];
      const more = hits.length > MAX_FOUND ? `${hits.length - MAX_FOUND} more. Write more to narrow it down.` : words.length && !hits.length ? "Nothing found. Lights, locks and other things in the list above are set there." : "";
      found.replaceChildren(...hits.slice(0, MAX_FOUND).map((a) => this._actionRow(user, a, false)), ...(more ? [h("div", { className: "row muted small" }, more)] : []));
    };
    const search = h("input", { type: "search", "aria-label": "Find an action", placeholder: "Find an action, for example weather", value: this._search, onInput: () => { this._search = search.value; show(); } });
    show();
    return card(
      "Allowed actions",
      "Single actions from any integration that an AI may run as this user. The integration can have its own setting for who may use them.",
      chosen.map((a) => this._actionRow(user, a, true)),
      h("div", { className: "body", style: "padding-top: 12px; border-top: 1px solid var(--line)" }, search),
      found,
    );
  }

  _actionRow(user, item, allowed) {
    const label = allowed ? "Remove" : "Allow";
    return h(
      "div",
      { className: "row", "data-action": item.action },
      h(
        "div",
        { className: "text" },
        h("div", {}, item.name),
        h("div", { className: "code muted" }, item.action),
        item.description ? h("div", { className: "muted small" }, item.description) : null,
        item.only_returns_data ? null : h("div", { className: "small risk" }, "Can change something"),
      ),
      h("button", { type: "button", "aria-label": `${label} ${item.action}`, onClick: () => this._setAction(user, item, !allowed) }, label),
    );
  }

  _addressCard() {
    const address = `${window.location.origin}/api/mcp`;
    const copy = async () => {
      try {
        await navigator.clipboard.writeText(address);
        this._toast("Copied");
      } catch {
        this._toast("Select the address and copy it yourself");
      }
    };
    return card(
      "Address for your AI",
      "The same for every AI. Sign in as the user whose access it should have. Connect it again when you give it something new.",
      h("div", { className: "body" }, h("div", { className: "code" }, address), h("div", { className: "end" }, h("button", { type: "button", onClick: copy }, icon("mdi:content-copy"), "Copy"))),
    );
  }

  _instructionsCard() {
    const save = h("button", { type: "button", className: "primary", disabled: this._draft === null, onClick: () => this._saveInstructions() }, "Save");
    const text = h("textarea", {
      "aria-label": "Instructions",
      maxlength: 10000,
      placeholder: "For example: The shopping list is called Groceries. Ask before you turn off the heating.",
      value: this._draft ?? this._data.instructions,
      onInput: () => {
        this._draft = text.value === this._data.instructions ? null : text.value;
        save.disabled = this._draft === null;
      },
    });
    return card("Instructions", "Every AI with access is asked to read this first.", h("div", { className: "body" }, text, h("div", { className: "end" }, save)));
  }
}

customElements.define("mcp-access-control-panel", McpAccessControlPanel);
