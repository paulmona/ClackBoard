// Lovelace card for composing a message: a live preview of the board, colour tiles, and a send button
// that posts through the integration's queue. Bundled into the integration, which serves it to the
// dashboard. The preview uses the TV app's own layout, so it wraps and centres the same way.
import { CODE_TO_CHAR, CODE_TO_EMOJI, COLOR_TILES, Grid, layout, parse, setSize } from "./chars";

interface Hass {
  states: Record<string, { state: string; attributes: Record<string, unknown> } | undefined>;
  callService(domain: string, service: string, data: Record<string, unknown>,
              target?: Record<string, unknown>): Promise<unknown>;
  callWS<T>(msg: Record<string, unknown>): Promise<T>;
}
interface Saved {
  favourites: string[];
  history: string[];
}
interface Config {
  entity?: string;
  title?: string;
}

const COLOURS = ["red", "orange", "yellow", "green", "blue", "violet", "white", "black"];
const COLOUR_CODE: Record<string, number> = { red: 63, orange: 64, yellow: 65, green: 66, blue: 67, violet: 68, white: 69, black: 70 };

const isBoard = (hass: Hass, id: string) => {
  const a = hass.states[id]?.attributes;
  return id.startsWith("sensor.") && !!a && "queue" in a && "rows" in a;
};

const STYLE = `
  ha-card { padding: 16px; }
  .head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
  .head h1 { font-size: 20px; font-weight: 400; margin: 0; flex: 1; }
  .board { container-type: inline-size; background: #0c0c0c; border-radius: 6px; padding: 6px; }
  .grid { display: grid; gap: 1.5px; }
  .t { aspect-ratio: 0.72; background: #181818; color: #f0f0ec; border-radius: 1.5px; display: flex;
       align-items: center; justify-content: center; overflow: hidden; line-height: 1;
       font: 600 var(--fs) "Helvetica Neue", Helvetica, Arial, sans-serif; }
  .live { color: var(--secondary-text-color); font-size: 12px; margin-top: 4px; }
  textarea { box-sizing: border-box; width: 100%; min-height: 64px; margin-top: 12px; padding: 8px;
             font: 16px monospace; text-transform: uppercase; resize: vertical; border-radius: 4px;
             border: 1px solid var(--divider-color); background: var(--card-background-color);
             color: var(--primary-text-color); }
  .palette { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .palette button { width: 32px; height: 32px; border-radius: 4px; cursor: pointer;
                    border: 1px solid var(--divider-color); }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 12px; }
  .row label { display: flex; align-items: center; gap: 6px; color: var(--secondary-text-color); }
  select, input[type=number] { font-size: 14px; padding: 4px; border-radius: 4px;
                               border: 1px solid var(--divider-color); background: var(--card-background-color);
                               color: var(--primary-text-color); }
  input[type=number] { width: 64px; }
  .send { margin-left: auto; padding: 8px 20px; font-size: 14px; border: 0; border-radius: 4px; cursor: pointer;
          background: var(--primary-color); color: var(--text-primary-color, #fff); }
  .send:disabled { opacity: 0.5; cursor: default; }
  .status { margin-top: 8px; font-size: 13px; color: var(--secondary-text-color); min-height: 1em; }
  .status.err { color: var(--error-color); }
  .save { padding: 8px 12px; font-size: 14px; border: 1px solid var(--divider-color); border-radius: 4px;
          cursor: pointer; background: none; color: var(--primary-text-color); }
  details { margin-top: 8px; }
  details[hidden] { display: none; }
  summary { cursor: pointer; color: var(--secondary-text-color); font-size: 14px; padding: 4px 0; }
  ul { list-style: none; margin: 0; padding: 0; }
  li { display: flex; align-items: center; gap: 4px; border-top: 1px solid var(--divider-color); }
  li .m { flex: 1; min-width: 0; padding: 8px 4px; cursor: pointer; font: 14px monospace; text-transform: uppercase;
          overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--primary-text-color); }
  li button { border: 0; background: none; cursor: pointer; padding: 8px; font-size: 14px;
              color: var(--primary-color); }
  .empty { font-size: 13px; color: var(--secondary-text-color); padding: 4px 0 8px; }
`;

class ClackBoardCard extends HTMLElement {
  private config: Config = {};
  private _hass?: Hass;
  private built = false;
  private els!: {
    title: HTMLElement; board: HTMLSelectElement; grid: HTMLElement; live: HTMLElement; text: HTMLTextAreaElement;
    priority: HTMLSelectElement; minutes: HTMLInputElement; send: HTMLButtonElement; status: HTMLElement;
    save: HTMLButtonElement; favs: HTMLDetailsElement; recent: HTMLDetailsElement; clear: HTMLButtonElement;
  };
  private saved: Saved = { favourites: [], history: [] };
  private shown = ""; // key of the grid last drawn, to skip redraws on unrelated state changes

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", selector: { entity: { domain: "sensor", integration: "clackboard" } } },
        { name: "title", selector: { text: {} } },
      ],
    };
  }

  static getStubConfig(hass: Hass): Config {
    return { entity: Object.keys(hass.states).find((id) => isBoard(hass, id)) };
  }

  setConfig(config: Config): void {
    this.config = { ...config };
    if (this.built) this.update();
  }

  set hass(hass: Hass) {
    this._hass = hass;
    if (!this.built) this.build();
    this.update();
  }

  getCardSize(): number {
    return 6;
  }

  private boards(): string[] {
    const hass = this._hass;
    return hass ? Object.keys(hass.states).filter((id) => isBoard(hass, id)).sort() : [];
  }

  private entity(): string | undefined {
    return this.els.board.value || this.config.entity || this.boards()[0];
  }

  private build(): void {
    const root = this.shadowRoot ?? this.attachShadow({ mode: "open" });
    root.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="head"><h1></h1><select class="boards" aria-label="Board"></select></div>
        <div class="board"><div class="grid"></div></div>
        <div class="live"></div>
        <textarea placeholder="Type a message" aria-label="Message"></textarea>
        <div class="palette">${COLOURS.map((c) =>
          `<button type="button" data-c="${c}" title="${c}" aria-label="${c} tile" style="background:${COLOR_TILES[COLOUR_CODE[c]]}"></button>`).join("")}</div>
        <div class="row">
          <label>Priority <select class="priority">
            <option value="normal">Normal</option><option value="alert">Alert</option><option value="ambient">Ambient</option>
          </select></label>
          <label>Minutes <input class="minutes" type="number" min="0" step="any" placeholder="auto"></label>
          <button type="button" class="save clear" title="Remove the message showing now" hidden>Clear</button>
          <button type="button" class="save star" title="Save as a favourite" aria-label="Save as a favourite" hidden>☆</button>
          <button type="button" class="send">Send</button>
        </div>
        <div class="status" role="status"></div>
        <details class="favs" open hidden><summary>Favourites</summary><ul></ul></details>
        <details class="recent" hidden><summary>Recent</summary><ul></ul></details>
      </ha-card>`;
    const q = <T extends HTMLElement>(s: string) => root.querySelector(s) as T;
    this.els = {
      title: q(".head h1"), board: q(".boards"), grid: q(".grid"), live: q(".live"), text: q("textarea"),
      priority: q(".priority"), minutes: q(".minutes"), send: q(".send"), status: q(".status"),
      save: q(".star"), favs: q(".favs"), recent: q(".recent"), clear: q(".clear"),
    };
    this.els.clear.addEventListener("click", () => this.clear());
    this.els.save.addEventListener("click", () => {
      const m = this.els.text.value.trim();
      if (m) this.store("/favourite", m).then(() => this.setStatus("Saved to favourites."));
      else this.setStatus("Type a message first.", true);
    });
    // Favourites and history live in the integration; an older version without them just hides the lists.
    this.ws("").then(() => {
      this.els.save.hidden = this.els.favs.hidden = this.els.recent.hidden = false;
    }, () => {});
    this.els.text.addEventListener("input", () => this.update());
    this.els.board.addEventListener("change", () => this.update());
    this.els.send.addEventListener("click", () => this.send(this.els.text.value.trim(), true));
    for (const b of Array.from(root.querySelectorAll<HTMLButtonElement>(".palette button"))) {
      b.addEventListener("click", () => this.insert(`{${b.dataset.c}}`));
    }
    this.built = true;
  }

  private insert(tag: string): void {
    const t = this.els.text;
    const at = t.selectionStart ?? t.value.length;
    t.value = t.value.slice(0, at) + tag + t.value.slice(t.selectionEnd ?? at);
    t.selectionStart = t.selectionEnd = at + tag.length;
    t.focus();
    this.update();
  }

  private update(): void {
    const hass = this._hass;
    if (!hass || !this.built) return;
    const boards = this.boards();
    const sel = this.els.board;
    const want = sel.value || this.config.entity || boards[0] || "";
    // Choosing a board only makes sense with more than one, or when the configured one is missing.
    if (sel.options.length !== boards.length || boards.some((b, i) => sel.options[i].value !== b)) {
      sel.innerHTML = boards.map((b) => `<option value="${b}"></option>`).join("");
      boards.forEach((b, i) => (sel.options[i].textContent = String(hass.states[b]?.attributes.friendly_name ?? b)));
    }
    sel.value = want;
    sel.hidden = boards.length < 2;
    const id = this.entity();
    const st = id ? hass.states[id] : undefined;
    const name = st && boards.length < 2 ? st.attributes.friendly_name : undefined;
    this.els.title.textContent = this.config.title ?? String(name ?? "ClackBoard");
    this.els.send.disabled = !st;
    if (!st) {
      this.setStatus(boards.length ? "" : "No ClackBoard board found.", true);
      return;
    }
    const a = st.attributes;
    // Clear removes a posted message. Content sources keep their own items up to date, so they are left alone.
    this.els.clear.hidden = !this.clearable(a.id);
    const typed = this.els.text.value;
    // With nothing typed, the preview shows what the board is showing now.
    const source = typed.trim() ? typed : String(a.message ?? "");
    // A source's title says what is showing; a generated id or the card's own slot says nothing useful.
    const what = /^(alert|normal|ambient)-\d+-\d+$|^card$|^idle$/.test(st.state) ? "" : `: ${st.state}`;
    this.els.live.textContent = typed.trim() ? "Preview" : `Showing now${what}`;
    const msg = parse(source);
    setSize(msg.rows ?? a.rows, msg.cols ?? a.cols);
    this.draw(msg.grid ?? layout(msg.text ?? ""));
  }

  private draw(grid: Grid): void {
    const key = JSON.stringify(grid);
    if (key === this.shown) return;
    this.shown = key;
    const cols = grid[0]?.length ?? 22;
    const g = this.els.grid;
    g.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;
    // Glyphs scale with the card's width (container query units), whatever the board's size.
    g.style.setProperty("--fs", `${(100 / cols) * 0.95}cqw`);
    g.innerHTML = "";
    for (const row of grid) {
      for (const code of row) {
        const t = document.createElement("div");
        t.className = "t";
        if (code in COLOR_TILES) t.style.background = COLOR_TILES[code];
        else t.textContent = CODE_TO_EMOJI[code]?.glyph ?? CODE_TO_CHAR[code] ?? "";
        g.appendChild(t);
      }
    }
  }

  private setStatus(text: string, err = false): void {
    this.els.status.textContent = text;
    this.els.status.classList.toggle("err", err);
  }

  private ws(cmd: string, data: Record<string, unknown> = {}): Promise<void> {
    return this._hass!.callWS<Saved>({ type: `clackboard/composer${cmd}`, ...data }).then((saved) => {
      this.saved = saved;
      this.renderLists();
    });
  }

  private store(cmd: string, message: string, keep = true): Promise<void> {
    return this.ws(cmd, cmd === "/favourite" ? { message, keep } : { message }).catch((err) =>
      this.setStatus(`Not saved: ${(err as Error).message ?? err}`, true));
  }

  private renderLists(): void {
    const list = (el: HTMLDetailsElement, items: string[], empty: string, fav: boolean) => {
      const ul = el.querySelector("ul")!;
      ul.innerHTML = items.length ? "" : `<div class="empty">${empty}</div>`;
      for (const m of fav ? [...items].reverse() : items) {
        const li = document.createElement("li");
        const text = document.createElement("span");
        text.className = "m";
        text.textContent = m.replace(/\\n|\n/g, " / ");
        text.title = "Edit";
        text.addEventListener("click", () => {
          this.els.text.value = m;
          this.els.text.focus();
          this.update();
        });
        const button = (label: string, title: string, fn: () => void) => {
          const b = document.createElement("button");
          b.type = "button";
          b.textContent = label;
          b.title = b.ariaLabel = title;
          b.addEventListener("click", fn);
          return b;
        };
        li.append(text, button("Send", "Send again", () => this.send(m, false)));
        li.append(fav ? button("✕", "Remove from favourites", () => this.store("/favourite", m, false))
                      : button("☆", "Save as a favourite", () => this.store("/favourite", m)));
        ul.appendChild(li);
      }
    };
    list(this.els.favs, this.saved.favourites, "Save a message with ☆ to send it again later.", true);
    list(this.els.recent, this.saved.history, "Messages you send appear here.", false);
  }

  private clearable(id: unknown): id is string {
    return typeof id === "string" && !id.startsWith("source_");
  }

  private async clear(): Promise<void> {
    const entity = this.entity();
    const id = entity ? this._hass?.states[entity]?.attributes.id : undefined;
    if (!this._hass || !entity || !this.clearable(id)) return;
    try {
      await this._hass.callService("clackboard", "clear", { id }, { entity_id: entity });
      this.setStatus("Cleared.");
    } catch (err) {
      this.setStatus(`Not cleared: ${(err as Error).message ?? err}`, true);
    }
  }

  private async send(message: string, typed: boolean): Promise<void> {
    const id = this.entity();
    if (!this._hass || !id || !message) return this.setStatus(message ? "" : "Type a message first.", !message);
    // One slot for the card, so a new message replaces the last one at once instead of queueing behind it.
    const data: Record<string, unknown> = { message, priority: this.els.priority.value, id: "card" };
    const minutes = parseFloat(this.els.minutes.value);
    if (minutes > 0) data.duration = Math.round(minutes * 60);
    this.els.send.disabled = true;
    try {
      await this._hass.callService("clackboard", "post", data, { entity_id: id });
      this.setStatus("Sent.");
      if (typed) this.els.text.value = "";
      this.update();
    } catch (err) {
      return this.setStatus(`Not sent: ${(err as Error).message ?? err}`, true);
    } finally {
      this.els.send.disabled = false;
    }
    if (!this.els.recent.hidden) this.store("/sent", message);
  }
}

if (!customElements.get("clackboard-card")) customElements.define("clackboard-card", ClackBoardCard);
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const w = window as any;
w.customCards = w.customCards ?? [];
if (!w.customCards.some((c: { type: string }) => c.type === "clackboard-card")) {
  w.customCards.push({
    type: "clackboard-card",
    name: "ClackBoard",
    description: "Compose a message with a live preview of the board, and send it.",
    preview: true,
  });
}
