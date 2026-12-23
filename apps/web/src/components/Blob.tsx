"use client";

// The blob: the sign that AI is working (SPEC.md section 11.2).
// Ported from `paint` in design/design-reference.html. A grid of square dots
// that breathes, shifts its outline, sends waves outward and leans its bright
// centre towards the pointer. Higher `energy` means more activity; a change
// of `kick` (for example on every keystroke) gives it a short pulse.
// With reduced motion it is one still image. It stops when not visible.

import { useEffect, useRef } from "react";

type Props = {
  /** Displayed size in CSS pixels. */
  size: number;
  /** Dots per side. The prototype uses 37 for large blobs and 17 for small ones. */
  cells?: number;
  /** 0.4 calm, about 1 while AI is working. */
  energy?: number;
  /** Change this value to give the blob a pulse. */
  kick?: number;
  className?: string;
};

type Motion = { energy: number; kick: number; lx: number; ly: number; gaze: { x: number; y: number; until: number } };

function paint(canvas: HTMLCanvasElement, cells: number, goal: number, m: Motion, t: number) {
  const g = canvas.getContext("2d");
  if (!g) return;
  m.energy += (goal - m.energy) * 0.03;
  m.kick *= 0.94;
  const e = m.energy;
  const drift = performance.now() > m.gaze.until;
  const gx = drift ? Math.sin(t * 0.43) * 0.42 : m.gaze.x;
  const gy = drift ? Math.cos(t * 0.31) * 0.34 : m.gaze.y;
  m.lx += (gx - m.lx) * 0.05;
  m.ly += (gy - m.ly) * 0.05;
  const beat = Math.pow(0.5 + 0.5 * Math.sin(t * (1.5 + e * 1.3)), 2);

  const W = canvas.width;
  const n = cells;
  const cell = W / n;
  const R0 = W * (0.33 + 0.035 * e);
  g.clearRect(0, 0, W, W);
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      const x = (i + 0.5) * cell - W / 2;
      const y = (j + 0.5) * cell - W / 2;
      const r = Math.hypot(x, y);
      const a = Math.atan2(y, x);
      const R =
        R0 *
        (1 + 0.09 * beat + 0.08 * m.kick) *
        (1 + 0.075 * Math.sin(2 * a + t * 0.7) + 0.055 * Math.sin(3 * a - t * 0.95) + 0.03 * Math.sin(5 * a + t * 1.4)) *
        (1 + 0.1 * (Math.cos(a) * m.lx + Math.sin(a) * m.ly));
      const k = 1 - r / R;
      if (k <= -0.06) continue;
      const px = x / R0 - m.lx * 0.55;
      const py = y / R0 - m.ly * 0.55;
      const focus = Math.exp(-(px * px + py * py) * 3.2);
      const wave = Math.pow(0.5 + 0.5 * Math.sin((r / W) * 26 - t * (2 + 2 * e)), 2);
      const grain = 0.5 + 0.5 * Math.sin(i * 12.9898 + j * 78.233 + t * 1.3);
      const edge = Math.min(1, Math.max(0, (k + 0.06) * 3.4));
      const v = Math.min(
        1,
        edge * (0.2 + 0.5 * focus + (0.22 + 0.2 * e) * wave * (0.5 + 0.5 * beat) + 0.1 * grain + 0.35 * m.kick * wave),
      );
      const z = cell * (0.12 + 0.72 * v);
      const s = v < 0.55 ? v / 0.55 : (v - 0.55) / 0.45;
      const c = v < 0.55 ? [74 + 145 * s, 10 - 10 * s, 52 + 96 * s] : [219 + 36 * s, 190 * s, 148 + 82 * s];
      g.fillStyle = `rgb(${Math.round(c[0])},${Math.round(c[1])},${Math.round(c[2])})`;
      g.fillRect(W / 2 + x - z / 2, W / 2 + y - z / 2, z, z);
    }
  }
}

export function Blob({ size, cells = 37, energy = 0.4, kick = 0, className }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const goal = useRef(energy);
  const motion = useRef<Motion>({ energy, kick: 0, lx: 0, ly: 0, gaze: { x: 0, y: 0, until: 0 } });

  useEffect(() => {
    goal.current = energy;
  }, [energy]);

  useEffect(() => {
    if (kick) motion.current.kick = Math.min(1, motion.current.kick + 0.35);
  }, [kick]);

  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = canvas.height = Math.round(size * scale);

    const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
    let frame = 0;
    let onScreen = true;

    const stop = () => {
      if (frame) cancelAnimationFrame(frame);
      frame = 0;
    };
    const start = () => {
      stop();
      if (calm.matches) {
        // One still image: the prototype's frame at t = 2.1 s, settled.
        motion.current.energy = goal.current;
        paint(canvas, cells, goal.current, motion.current, 2.1);
        return;
      }
      if (!onScreen || document.hidden) return;
      const step = (ms: number) => {
        paint(canvas, cells, goal.current, motion.current, ms / 1000);
        frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    };

    const onMove = (e: PointerEvent) => {
      const b = canvas.getBoundingClientRect();
      const dx = (e.clientX - b.left - b.width / 2) / (b.width || 1);
      const dy = (e.clientY - b.top - b.height / 2) / (b.height || 1);
      const l = Math.max(1, Math.hypot(dx, dy) / 0.9);
      motion.current.gaze = { x: dx / l, y: dy / l, until: performance.now() + 2500 };
    };
    const seen = new IntersectionObserver(([entry]) => {
      onScreen = entry?.isIntersecting ?? true;
      start();
    });

    seen.observe(canvas);
    window.addEventListener("pointermove", onMove);
    document.addEventListener("visibilitychange", start);
    calm.addEventListener("change", start);
    start();
    return () => {
      stop();
      seen.disconnect();
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("visibilitychange", start);
      calm.removeEventListener("change", start);
    };
  }, [size, cells]);

  return (
    <canvas
      ref={ref}
      aria-hidden="true"
      className={className}
      style={{ display: "block", width: "100%", maxWidth: size, aspectRatio: "1 / 1" }}
    />
  );
}
