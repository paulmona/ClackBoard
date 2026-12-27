// Home Assistant WebSocket API client. The board connects out to HA and watches one entity,
// because TV app platforms can open connections but cannot reliably accept them.

export type Status = "connecting" | "connected" | "auth_failed" | "disconnected";
/** Timer kept by the ClackBoard integration: when it ends (epoch seconds), or seconds left while paused. */
export type Timer = { ends_at: number; paused: number | null } | null;

function wsUrl(url: string): string {
  return url.replace(/^http/, "ws").replace(/\/$/, "") + "/api/websocket";
}

export class HomeAssistant {
  private ws: WebSocket | null = null;
  private nextId = 1;
  private retryMs = 1000;
  private ping: number | undefined;
  private stopped = false;
  // A connection can die without a close event (TV asleep, Wi-Fi drop, a suspended app brought back), and
  // then the board would freeze on its last message for good. Any message from HA, including the answer
  // to a ping, proves the connection is alive; silence for longer than this means it is not.
  private lastHeard = 0;
  private static readonly SILENCE_MS = 45000;
  // Home Assistant's clock minus this device's, in seconds. A Tizen web app's clock can be far off even when
  // the TV's menu clock is right, and a timer's ends_at is in HA's time; a 13-minute timer once showed
  // 499,336 hours. Measured on connecting and every minute (clockId), and from each fresh change, whose
  // "lu" is HA's time at that moment.
  private skew = 0;
  private skewReported = false;

  constructor(
    private url: string,
    private token: string,
    private entityId: string,
    private onMessage: (text: string) => void,
    private onCommand: (data: Record<string, unknown>) => void,
    private onTimer: (t: Timer, up: boolean) => void,
    private onStatus: (s: Status) => void = () => {},
    private onSize: (rows: unknown, cols: unknown) => void = () => {},
  ) {
    this.connect();
    // A TV app resumed from the background may hold a connection that died while it was suspended.
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") this.reconnect();
    });
  }

  close(): void {
    this.stopped = true;
    window.clearInterval(this.ping);
    const ws = this.ws;
    this.ws = null;
    ws?.close();
  }

  private connect(): void {
    if (this.stopped) return;
    this.onStatus("connecting");
    const ws = new WebSocket(wsUrl(this.url));
    this.ws = ws;
    this.lastHeard = Date.now();
    ws.onmessage = (ev) => {
      if (this.ws !== ws) return;
      this.lastHeard = Date.now();
      this.handle(JSON.parse(ev.data as string));
    };
    ws.onclose = () => {
      // A connection dropped by reconnect() closes after its replacement exists; leave the new one alone.
      if (this.ws !== ws) return;
      window.clearInterval(this.ping);
      this.onStatus("disconnected");
      window.setTimeout(() => this.connect(), this.retryMs);
      this.retryMs = Math.min(this.retryMs * 2, 60000);
    };
  }

  /** Drop the current connection, whatever state it is in, and open a new one. */
  private reconnect(): void {
    if (this.stopped || !this.ws) return;
    window.clearInterval(this.ping);
    const ws = this.ws;
    this.ws = null;
    ws.close();
    this.onStatus("disconnected");
    this.retryMs = 1000;
    this.connect();
  }

  private send(msg: Record<string, unknown>): number {
    const id = this.nextId++;
    this.ws?.send(JSON.stringify({ id, ...msg }));
    return id;
  }

  private entitiesId = 0;
  private attrs: Record<string, unknown> = {};
  private commandsId = 0;
  private clockId = 0;

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private handle(msg: any): void {
    switch (msg.type) {
      case "auth_required":
        this.ws?.send(JSON.stringify({ type: "auth", access_token: this.token }));
        break;
      case "auth_invalid":
        this.onStatus("auth_failed");
        this.ws = null; // stop reconnecting with a bad token
        break;
      case "auth_ok":
        this.retryMs = 1000;
        this.onStatus("connected");
        // subscribe_entities sends the current state first, then changes, and works for non-admin
        // users (subscribe_trigger is admin-only).
        this.entitiesId = this.send({ type: "subscribe_entities", entity_ids: [this.entityId] });
        // Commands (timers) arrive as clackboard_timer events fired from HA scripts or automations.
        // HA lets only admin users subscribe to custom events; without admin, timers just never arrive.
        this.commandsId = this.send({ type: "subscribe_events", event_type: "clackboard_timer" });
        // HA's clock, now and every minute: the state it sends first says nothing about the time.
        this.clockId = this.send({ type: "render_template", template: "{{ now().timestamp() }}" });
        window.clearInterval(this.ping);
        this.ping = window.setInterval(() => {
          if (Date.now() - this.lastHeard > HomeAssistant.SILENCE_MS) this.reconnect();
          else this.send({ type: "ping" });
        }, 15000);
        break;
      case "event":
        if (msg.id === this.entitiesId) {
          // "a" carries the full state on subscribe; "c" carries diffs: "+" what changed, "-" removed attributes.
          const added = msg.event?.a?.[this.entityId];
          const diff = msg.event?.c?.[this.entityId];
          if (added) {
            this.attrs = { ...added.a };
            this.entity(added.s, this.attrs);
          } else if (diff) {
            if (typeof diff["+"]?.lu === "number") this.measureSkew(diff["+"].lu);
            for (const k of diff["-"]?.a ?? []) delete this.attrs[k];
            Object.assign(this.attrs, diff["+"]?.a);
            this.entity(diff["+"]?.s, diff["+"]?.a ?? {});
          }
        } else if (msg.id === this.clockId) {
          const t = Number(msg.event?.result);
          if (t > 0) this.measureSkew(t);
        } else if (msg.id === this.commandsId && msg.event?.data) {
          this.onCommand(msg.event.data);
        }
        break;
    }
  }

  // The ClackBoard integration's sensor carries the message and timer in attributes (no 255-character
  // limit, and an empty message means a blank board); a text helper carries the message as its state.
  private entity(state: string | undefined, changed: Record<string, unknown>): void {
    if ("message" in this.attrs) {
      // The board's size comes first, so the message is laid out at the new size.
      if ("rows" in changed || "cols" in changed) this.onSize(this.attrs.rows, this.attrs.cols);
      if ("message" in changed) this.onMessage(String(changed.message ?? ""));
      if ("timer" in changed || "timer_up" in changed) this.sendTimer();
    } else {
      this.deliver(state);
    }
  }

  // An integration from before timers took turns has no timer_up: the timer is always up.
  private sendTimer(): void {
    this.onTimer(this.toLocal((this.attrs.timer as Timer) ?? null), this.attrs.timer_up !== false);
  }

  private measureSkew(haNow: number): void {
    const before = this.skew;
    this.skew = haNow - Date.now() / 1000;
    // A timer that was already running when we connected came before the first measurement.
    if (Math.abs(this.skew - before) > 2 && this.attrs.timer) this.sendTimer();
    // Over a few seconds is a wrong clock, not network delay; say so once in HA's log so it can be seen.
    if (Math.abs(this.skew) > 5 && !this.skewReported) {
      this.skewReported = true;
      this.send({
        type: "call_service", domain: "system_log", service: "write",
        service_data: {
          level: "warning", logger: "clackboard.board",
          message: `ClackBoard showing ${this.entityId}: this device's clock is ${Math.round(-this.skew)} s off Home Assistant's; timers are corrected for it`,
        },
      });
    }
  }

  private toLocal(t: Timer): Timer {
    return t && t.paused === null ? { ends_at: t.ends_at - this.skew, paused: null } : t;
  }

  private deliver(state: string | undefined): void {
    if (state && state !== "unknown" && state !== "unavailable") this.onMessage(state);
  }
}

// One-shot check for the setup screen. Resolves to null when the token works and the
// entity exists, otherwise to a message for the user.
export function testConnection(url: string, token: string, entityId: string): Promise<string | null> {
  return new Promise((resolve) => {
    let ws: WebSocket | undefined;
    const done = (err: string | null) => {
      window.clearTimeout(timer);
      if (ws) ws.onclose = ws.onerror = null;
      ws?.close();
      resolve(err);
    };
    const timer = window.setTimeout(() => done("Home Assistant did not answer. Check the address."), 10000);
    try {
      ws = new WebSocket(wsUrl(url));
    } catch {
      return done("That address is not valid.");
    }
    ws.onerror = ws.onclose = () => done("Could not reach Home Assistant at that address.");
    ws.onmessage = (ev) => {
      const m = JSON.parse(ev.data as string);
      if (m.type === "auth_required") ws!.send(JSON.stringify({ type: "auth", access_token: token }));
      else if (m.type === "auth_invalid") done("Home Assistant rejected the token.");
      else if (m.type === "auth_ok") ws!.send(JSON.stringify({ id: 1, type: "get_states" }));
      else if (m.type === "result" && m.id === 1) {
        const found = m.success && (m.result as { entity_id: string }[]).some((s) => s.entity_id === entityId);
        done(found ? null : `Connected, but ${entityId} does not exist in Home Assistant.`);
      }
    };
  });
}
