// Timer that ClackBoard runs itself, driven by clackboard_timer events from Home Assistant:
//   { action: "start", duration: 600 | "10:00" | { minutes: 10 } }, or pause, resume, cancel.
// The board counts locally, so nothing in HA needs to tick.

const DONE_MS = 30000; // how long "TIME'S UP" stays before the message returns
export const TIMES_UP = "TIME'S UP";

/** Seconds from a number, "h:mm:ss" / "m:ss" string, or HA duration object; NaN if unusable. */
export function parseDuration(d: unknown): number {
  if (typeof d === "number") return d;
  if (typeof d === "string") {
    return d.trim() ? d.split(":").reduce((acc, part) => acc * 60 + Number(part), 0) : NaN;
  }
  if (d && typeof d === "object") {
    const o = d as Record<string, unknown>;
    return ((Number(o.days) || 0) * 24 + (Number(o.hours) || 0)) * 3600 + (Number(o.minutes) || 0) * 60 + (Number(o.seconds) || 0);
  }
  return NaN;
}

export function format(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  const pad = (n: number) => (n < 10 ? "0" : "") + n;
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

export class Countdown {
  private endsAt = 0;
  private paused: number | null = null; // seconds left while paused
  private running = false;
  private doneUntil = 0;
  /** The integration's turn-taking: true while the message underneath has its turn. */
  hidden = false;

  command(data: Record<string, unknown>, now = Date.now()): void {
    const action = data.action ?? "start";
    if (action === "start") {
      const sec = parseDuration(data.duration);
      if (!(sec > 0)) return;
      this.endsAt = now + sec * 1000;
      this.paused = null;
      this.running = true;
      this.doneUntil = 0;
    } else if (action === "pause" && this.running && this.paused === null) {
      this.paused = Math.max(0, Math.ceil((this.endsAt - now) / 1000));
    } else if (action === "resume" && this.paused !== null) {
      this.endsAt = now + this.paused * 1000;
      this.paused = null;
    } else if (action === "cancel") {
      this.running = false;
      this.paused = null;
      this.doneUntil = 0;
    }
  }

  /** Follow a timer kept by the ClackBoard integration instead of clackboard_timer events. */
  sync(t: { ends_at: number; paused: number | null } | null, now = Date.now()): void {
    if (!t) return this.command({ action: "cancel" });
    this.doneUntil = 0;
    if (t.paused !== null) {
      this.running = true;
      this.paused = t.paused;
      return;
    }
    this.paused = null;
    this.endsAt = t.ends_at * 1000;
    // A timer that finished before we heard of it (TV was off) is not worth a late TIME'S UP.
    this.running = this.endsAt > now;
  }

  /** Ends TIME'S UP early. Returns false when it is not showing, so the key can do its usual job. */
  dismiss(now = Date.now()): boolean {
    if (this.running || this.paused !== null || now >= this.doneUntil) return false;
    this.doneUntil = 0;
    return true;
  }

  /** What the board should show for the timer right now, or null to show the message. */
  text(now = Date.now()): string | null {
    if (this.paused !== null) return this.hidden ? null : `TIMER PAUSED\n${format(this.paused)}`;
    if (this.running && now >= this.endsAt) {
      this.running = false;
      this.doneUntil = this.endsAt + DONE_MS;
    }
    if (this.running) return this.hidden ? null : `TIMER\n${format(Math.ceil((this.endsAt - now) / 1000))}`;
    if (now < this.doneUntil) return TIMES_UP;
    return null;
  }
}
