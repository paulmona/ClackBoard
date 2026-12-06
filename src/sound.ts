// Synthesised split-flap clacks: no sample files to ship or license.

type AudioCtor = typeof AudioContext;
export type Rand = () => number;

const VARIANTS = 10;
const VOICES_PER_SEC = 180; // about 3 per frame at 60 fps

/** One clack as raw samples, peak-normalised to 1. Pure, so tools can render it offline. */
export function clackSamples(rate: number, rand: Rand = Math.random): Float32Array {
  const n = Math.floor(rate * (0.018 + rand() * 0.014));
  const d = new Float32Array(n);
  const decay = 180 + rand() * 80;
  const freq = 140 + rand() * 80;
  let prev = 0;
  let peak = 0;
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    const noise = rand() * 2 - 1;
    // Crude high-pass: plastic flap snap is mostly upper-mid frequencies.
    const snap = (noise - prev * 0.85) * Math.exp(-t * decay);
    prev = noise;
    const thump = Math.sin(2 * Math.PI * freq * t) * Math.exp(-t * 120) * 0.6;
    d[i] = snap * 0.5 + thump;
    peak = Math.max(peak, Math.abs(d[i]));
  }
  for (let i = 0; i < n; i++) d[i] /= peak;
  return d;
}

export interface Voice {
  variant: number; // which pre-rendered tick
  offset: number; // seconds from now
  gain: number;
  rate: number; // playback rate, small pitch variation
  pan: number; // -0.7 left to 0.7 right
}

/**
 * Which ticks to play for one animation frame. `landed` holds the column fraction (0 left,
 * 1 right) of every flap that dropped since the last frame; `frameSec` is that frame's length.
 * A real board is a wash of overlapping ticks, so a busy frame plays a sample of them spread
 * at random across the frame, never all at its start, which would tick at the frame rate.
 */
export function schedule(landed: number[], frameSec: number, rand: Rand = Math.random): Voice[] {
  if (!landed.length) return [];
  // TV browsers often draw at 20-30 fps, not 60. Starting every clack in the first 16 ms of a
  // 40 ms frame bunches them into a pulse at the frame rate, which is heard as a buzz. Spread
  // them over the whole frame, and scale the voice count with its length so the density holds.
  const span = Math.min(Math.max(frameSec, 0.008), 0.1);
  const count = Math.min(landed.length, Math.max(1, Math.round(VOICES_PER_SEC * span)));
  const level = Math.min(1, 0.35 + landed.length / 40);
  const voices: Voice[] = [];
  for (let i = 0; i < count; i++) {
    const col = landed[Math.floor(rand() * landed.length)];
    voices.push({
      variant: Math.floor(rand() * VARIANTS),
      offset: rand() * span,
      gain: level,
      rate: 1,
      pan: col * 1.4 - 0.7,
    });
  }
  return voices;
}

// An old mechanical kitchen timer: a hammer striking a small bell about 24 times a second,
// in three bursts. Bell partials are inharmonic, which is what makes it sound like metal.
function bell(ctx: AudioContext): AudioBuffer {
  const rate = ctx.sampleRate;
  const BURST = 1.4, GAP = 0.5, BURSTS = 3, STRIKES_PER_SEC = 24;
  const n = Math.floor(rate * (BURSTS * (BURST + GAP)));
  const buf = ctx.createBuffer(1, n, rate);
  const d = buf.getChannelData(0);
  const f0 = 2300;
  const partials = [
    { f: f0, hit: 0.9, decay: 7 },
    { f: f0 * 2.76, hit: 0.45, decay: 13 },
    { f: f0 * 5.4, hit: 0.22, decay: 22 },
    { f: f0 * 8.93, hit: 0.1, decay: 32 },
  ].map((p) => ({ ...p, a: 0, k: Math.exp(-p.decay / rate), w: (2 * Math.PI * p.f) / rate }));
  const strike = Math.floor(rate / STRIKES_PER_SEC);
  const click = Math.floor(rate * 0.002);
  let peak = 0;
  for (let i = 0; i < n; i++) {
    const t = i / rate;
    const inBurst = t % (BURST + GAP) < BURST;
    const struck = inBurst && i % strike === 0;
    let v = 0;
    for (const p of partials) {
      if (struck) p.a += p.hit * (0.85 + Math.random() * 0.3);
      p.a *= p.k;
      v += p.a * Math.sin(p.w * i);
    }
    if (inBurst && i % strike < click) v += (Math.random() * 2 - 1) * 0.3;
    d[i] = v;
    peak = Math.max(peak, Math.abs(v));
  }
  for (let i = 0; i < n; i++) d[i] = (d[i] / peak) * 0.9;
  return buf;
}

export class FlapSound {
  private ctx: AudioContext | null = null;
  private buffers: AudioBuffer[] = [];
  private master: GainNode | null = null;
  private bellBuf: AudioBuffer | null = null;
  private ringing: AudioBufferSourceNode | null = null;

  constructor(volume = 0.6) {
    const Ctor: AudioCtor | undefined =
      window.AudioContext ?? (window as unknown as { webkitAudioContext?: AudioCtor }).webkitAudioContext;
    if (!Ctor) return;
    this.ctx = new Ctor();
    this.master = this.ctx.createGain();
    this.master.gain.value = volume;
    this.master.connect(this.ctx.destination);
    for (let i = 0; i < VARIANTS; i++) {
      const data = clackSamples(this.ctx.sampleRate);
      const buf = this.ctx.createBuffer(1, data.length, this.ctx.sampleRate);
      buf.getChannelData(0).set(data);
      this.buffers.push(buf);
    }
  }

  /** Browsers may start audio suspended until a key press. Tizen also suspends it when the app is launched
   * remotely or comes back from the background (art mode), and no key press follows; so every sound retries. */
  resume(): void {
    if (this.ctx && this.ctx.state === "suspended") void this.ctx.resume();
  }

  /** Rings the timer bell for a few seconds; it stops on its own. */
  ring(): void {
    const ctx = this.ctx;
    if (!ctx || !this.master) return;
    if (ctx.state !== "running") return this.resume();
    this.stopRing();
    this.bellBuf = this.bellBuf ?? bell(ctx);
    const src = ctx.createBufferSource();
    src.buffer = this.bellBuf;
    const g = ctx.createGain();
    g.gain.value = 0.5;
    src.connect(g);
    g.connect(this.master);
    src.onended = () => {
      if (this.ringing === src) this.ringing = null;
    };
    src.start(ctx.currentTime);
    this.ringing = src;
  }

  stopRing(): void {
    if (!this.ringing || !this.ctx) return;
    this.ringing.stop(this.ctx.currentTime);
    this.ringing = null;
  }

  private lastPlay = 0;

  play(landed: number[]): void {
    const ctx = this.ctx;
    if (!ctx || !this.master) return;
    if (ctx.state !== "running") return this.resume();
    const t = ctx.currentTime;
    const frameSec = this.lastPlay ? t - this.lastPlay : 1 / 60;
    this.lastPlay = t;
    for (const v of schedule(landed, frameSec)) {
      const src = ctx.createBufferSource();
      src.buffer = this.buffers[v.variant];
      src.playbackRate.value = v.rate;
      const g = ctx.createGain();
      g.gain.value = v.gain;
      src.connect(g);
      let out: AudioNode = g;
      if (ctx.createStereoPanner) {
        const pan = ctx.createStereoPanner();
        pan.pan.value = v.pan;
        g.connect(pan);
        out = pan;
      }
      out.connect(this.master);
      src.start(t + v.offset);
    }
  }
}
