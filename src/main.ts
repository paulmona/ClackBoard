import { Board } from "./board";
import { EmojiStyle, layout, parse, setSize, toEmojiStyle } from "./chars";
import { Countdown, TIMES_UP } from "./countdown";
import { HomeAssistant } from "./ha";
import { loadSettings, Settings, Setup } from "./setup";
import { FlapSound } from "./sound";
import { isEntrance, isSpeed, isStyle, plan } from "./transitions";

// Optional defaults injected at build time from .env. Settings saved on the setup screen
// override them, and URL parameters override both for development.
declare const __CONFIG__: { haUrl: string; haToken: string; entity: string; emoji: string; close: string; artApp: string };
declare const tizen:
  | {
      application: {
        getCurrentApplication(): { exit(): void };
        launch(id: string, onSuccess?: () => void, onError?: (e: { name: string }) => void): void;
      };
    }
  | undefined;

const KEY_ENTER = 13;
const KEY_BACK = 10009;
// With close=empty, the app closes itself once the board has shown a message and then stayed blank
// this long, so whatever launched it (an automation, say) needn't come back to close it.
const CLOSE_AFTER_MS = 3000;
// On a Samsung Frame, closing an app lands on the TV input, not on the art. Opening the art app first
// puts the Frame back in Art Mode.
const FRAME_ART_APP = "org.tizen.art-app";

const DEMO = [
  "HELLO",
  "{red}{orange}{yellow}{green}{blue}{violet}\nCLACKBOARD\n{violet}{blue}{green}{yellow}{orange}{red}",
  "THE BEST WAY TO PREDICT THE FUTURE IS TO INVENT IT",
];

function param(name: string): string | null {
  const m = new RegExp(`[?&]${name}=([^&]*)`).exec(location.search);
  return m ? decodeURIComponent(m[1].replace(/\+/g, " ")) : null;
}

function start(): void {
  const cv = document.getElementById("board") as HTMLCanvasElement;
  const w = window.innerWidth || 1920;
  const h = window.innerHeight || 1080;
  cv.width = w;
  cv.height = h;
  const ctx = cv.getContext("2d", { alpha: false })!;
  setSize(param("rows"), param("cols")); // for testing; Home Assistant or a message can change it
  let board = new Board(ctx, w, h);
  const sound = param("mute") ? null : new FlapSound();
  const status = document.getElementById("status")!;

  let now = performance.now();
  // The latest message stays underneath a running timer and comes back when it ends.
  let message = "";
  let timerText: string | null = null;
  const countdown = new Countdown();
  // The first message with anything on it, after the app starts, makes the board's entrance.
  let entered = false;
  // A new size rebuilds the board blank, and the next message makes its entrance again.
  // A size that is already showing changes nothing.
  const resize = (rows: unknown, cols: unknown): boolean => {
    if (!setSize(rows, cols)) return false;
    board = new Board(ctx, w, h);
    entered = false;
    return true;
  };
  // A message's own transition or speed wins, then a URL parameter, then the setup screen's choice.
  // Emoji style: a message's own, then a URL parameter, then the build's default.
  const emojiStyle: EmojiStyle = toEmojiStyle(param("emoji")) ?? toEmojiStyle(__CONFIG__.emoji) ?? "mono";
  const flip = (text: string, at: number) => {
    const m = parse(text, emojiStyle);
    if (m.rows !== undefined || m.cols !== undefined) resize(m.rows, m.cols);
    const grid = m.grid ?? layout(m.text ?? "", toEmojiStyle(m.emoji) ?? emojiStyle);
    if (!entered && grid.some((row) => row.some((code) => code !== 0))) {
      entered = true;
      const how = [m.entrance, param("entrance")].find(isEntrance) ?? "flip";
      if (how === "instant") return board.place(grid);
      if (how === "scramble") board.scramble();
    }
    const tr = [m.transition, param("transition")].find(isStyle) ?? setup.look.transition;
    const sp = [m.speed, param("speed")].find(isSpeed) ?? setup.look.speed;
    board.set(grid, at, false, plan(tr, sp));
  };
  // Close-when-empty, opt-in: a URL parameter, then the build's setting.
  const closeWhenEmpty = (param("close") ?? __CONFIG__.close) === "empty";
  const artApp = param("art") ?? __CONFIG__.artApp ?? FRAME_ART_APP;
  let hadMessage = false;
  let blankSince = 0;
  let closing = false;
  const close = () => {
    closing = true;
    if (typeof tizen === "undefined") return;
    const exit = () => tizen!.application.getCurrentApplication().exit();
    if (!artApp) return exit();
    // If the art app won't open (not a Frame, or not allowed), stay up rather than drop to the TV input.
    try {
      tizen.application.launch(artApp, exit, () => undefined);
    } catch {
      /* stay up */
    }
  };
  // Count only what was on screen: a hidden app (the TV switched to something else) must never act,
  // and the art app can leave ClackBoard running in the background, so each return starts afresh.
  document.addEventListener("visibilitychange", () => {
    hadMessage = !document.hidden && !!message.trim();
    blankSince = 0;
    closing = false;
  });
  const show = (text: string) => {
    message = text;
    if (text.trim() && !document.hidden) hadMessage = true;
    if (timerText === null) flip(text, now + 300);
  };

  const saved = loadSettings();
  let current: Partial<Settings> = {
    haUrl: param("ha") ?? saved.haUrl ?? __CONFIG__.haUrl,
    token: param("token") ?? saved.token ?? __CONFIG__.haToken,
    entity: param("entity") ?? saved.entity ?? __CONFIG__.entity,
  };
  const complete = (s: Partial<Settings>): s is Settings => !!(s.haUrl && s.token && s.entity);

  let ha: HomeAssistant | null = null;
  const connect = (s: Settings) => {
    ha?.close();
    current = s;
    status.textContent = "";
    ha = new HomeAssistant(s.haUrl, s.token, s.entity, show, (cmd) => countdown.command(cmd), (t, up) => {
      countdown.hidden = !up;
      countdown.sync(t);
    }, (st) => {
      // Stay quiet when healthy; only show problems, in a corner.
      if (st === "connected") status.textContent = "";
      else if (st === "disconnected") status.textContent = "NOT CONNECTED TO HOME ASSISTANT \u00b7 PRESS OK FOR SETTINGS";
      else if (st === "auth_failed") setup.show(current, "Home Assistant rejected the token.", false);
    }, (rows, cols) => {
      // The integration's board size. Re-lay the current message if the size really changed.
      if (resize(rows, cols) && timerText === null) flip(message, now + 300);
    });
  };
  const setup = new Setup(connect);

  const first = param("message");
  const demo = param("demo") !== null;
  let demoIdx = 0;
  let settledAt = 0;
  if (first) show(first);
  else if (demo) show(DEMO[demoIdx++]);
  if (complete(current)) connect(current);
  else if (!first && !demo) {
    board.set(layout("CLACKBOARD"), now + 300);
    setup.show(current);
  }

  // Remote keys (and any key press in a browser) unlock audio where autoplay is blocked.
  // OK or a tap while TIME'S UP is showing silences the bell and brings the message back.
  const dismissTimer = () => {
    if (!countdown.dismiss()) return false;
    sound?.stopRing();
    return true;
  };
  document.addEventListener("keydown", (e) => {
    sound?.resume();
    if (setup.isOpen) setup.key(e);
    else if (e.keyCode === KEY_ENTER && dismissTimer()) e.preventDefault();
    else if (e.keyCode === KEY_ENTER) {
      e.preventDefault();
      setup.show(current, "", complete(current));
    } else if (e.keyCode === KEY_BACK && typeof tizen !== "undefined") {
      tizen.application.getCurrentApplication().exit();
    }
  });
  // Phones and tablets have no OK key, so a tap on the board opens the settings too.
  document.addEventListener("click", () => {
    sound?.resume();
    if (!setup.isOpen && !dismissTimer()) setup.show(current, "", complete(current));
  });
  sound?.resume();

  const frame = (t: number) => {
    now = t;
    const landed = board.update(t);
    sound?.play(landed);
    const tt = countdown.text();
    if (tt !== timerText) {
      if (tt === TIMES_UP) sound?.ring();
      else sound?.stopRing();
      if (tt !== null) board.set(layout(tt), t, timerText !== null);
      else flip(message, t);
      timerText = tt;
    }
    board.draw();
    if (closeWhenEmpty && hadMessage && !closing && !document.hidden) {
      const blank = !message.trim() && timerText === null && !setup.isOpen && !board.busy();
      if (!blank) blankSince = 0;
      else if (!blankSince) blankSince = t;
      else if (t - blankSince > CLOSE_AFTER_MS) close();
    }
    if (demo && !board.busy()) {
      settledAt = settledAt || t;
      if (t - settledAt > 8000) {
        show(DEMO[demoIdx++ % DEMO.length]);
        settledAt = 0;
      }
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
}

if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
