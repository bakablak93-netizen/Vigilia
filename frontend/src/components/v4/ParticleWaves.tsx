import React, { useEffect, useRef } from "react";

interface ParticleWavesProps {
  /** false = the "animated background" setting is off: one still frame, no animation loop. */
  enabled?: boolean;
  /** true = stop the loop and keep the last frame (e.g. while a heavy drawer is open). */
  paused?: boolean;
}

interface Particle {
  bi: number; // band index
  x: number; // 0..1 position along the wave
  off: number; // strand offset inside the band, px
  amp: number;
  ph0: number;
  fr: number;
  s: number; // phase speed (sign = direction)
  by: number; // band baseline, share of height
  jy: number; // per-particle vertical jitter, px
  sz: number;
  tw: number; // twinkle phase
  dr: number; // horizontal drift speed
  rank: number; // 0..1, particles with rank > density are skipped when the frame budget is tight
}

// Six bands; each band is a tight bundle of n strands with their own amplitude / phase.
const BANDS = [
  { y: 0.08, a: 30, f: 0.0042, s: 0.5, p: 0.0, n: 7 },
  { y: 0.24, a: 46, f: 0.0031, s: -0.38, p: 1.7, n: 9 },
  { y: 0.42, a: 36, f: 0.0049, s: 0.46, p: 3.1, n: 6 },
  { y: 0.58, a: 52, f: 0.0027, s: -0.33, p: 4.4, n: 10 },
  { y: 0.76, a: 38, f: 0.004, s: 0.42, p: 2.2, n: 7 },
  { y: 0.93, a: 48, f: 0.0034, s: -0.46, p: 5.3, n: 8 },
];

const MAX_DPR = 1.5;
const MIN_DENSITY = 0.3;
const TARGET_FPS = 50;
const ALPHA_LEVELS = 16;

/** Same particles on every load: Park–Miller generator with a fixed seed. */
function buildParticles(): Particle[] {
  let seed = 7;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  };
  const pts: Particle[] = [];
  BANDS.forEach((B, bi) => {
    for (let k = 0; k < B.n; k++) {
      const off = (k - (B.n - 1) / 2) * 2.4 + (rnd() - 0.5) * 1.5;
      const amp = B.a * (0.92 + rnd() * 0.16);
      const ph0 = B.p + (rnd() - 0.5) * 0.35;
      const fr = B.f * (0.9 + rnd() * 0.2);
      // ≈150 particles per strand × 47 strands ≈ 7 000 particles.
      const count = 100 + Math.floor(rnd() * 100);
      for (let j = 0; j < count; j++) {
        pts.push({
          bi,
          x: rnd(),
          off,
          amp,
          ph0,
          fr,
          s: B.s,
          by: B.y,
          jy: (rnd() - 0.5) * 2.2,
          sz: 0.8 + rnd() * 1.6,
          tw: rnd() * 6.28,
          dr: (rnd() - 0.5) * 0.012,
          rank: rnd(),
        });
      }
    }
  });
  return pts;
}

/**
 * Full-screen background: six waves made of ~7 000 particles on a 2D canvas.
 * Fixed behind the content, never catches the pointer. A dark radial spot in the middle keeps the
 * waves to the edges, away from the numbers. Stops in a hidden tab, draws one still frame under
 * prefers-reduced-motion, caps devicePixelRatio at 1.5 and drops particles when the frame rate
 * falls below 50 fps.
 */
export const ParticleWaves: React.FC<ParticleWavesProps> = ({ enabled = true, paused = false }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const particlesRef = useRef<Particle[] | null>(null);
  // Share of particles drawn; lowered when the frame rate drops, kept across re-renders.
  const densityRef = useRef(1);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d", { alpha: false });
    if (!ctx) return;
    if (!particlesRef.current) particlesRef.current = buildParticles();
    const pts = particlesRef.current;

    const reduceMq = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reduce = reduceMq.matches;
    let w = 0;
    let h = 0;
    let dpr = 1;
    let raf = 0;
    let mx = 0; // smoothed mouse offset, -0.5..0.5
    let mxTarget = 0;
    let lastT = 0;
    // frame-rate probe: frames and time since the last density decision
    let probeFrames = 0;
    let probeTime = 0;
    // The first window after start covers page load and font decoding: measured, never acted on.
    let warmedUp = false;
    const xs = new Float32Array(pts.length);
    const ys = new Float32Array(pts.length);
    const ss = new Float32Array(pts.length);
    const bucket = new Int16Array(pts.length);

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, MAX_DPR);
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
    };

    const draw = (ts: number) => {
      const t = reduce || !enabled ? 0 : ts / 1000;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.globalAlpha = 1;
      ctx.fillStyle = "#050807";
      ctx.fillRect(0, 0, w, h);

      const glitch = !reduce && enabled && t % 7 < 0.22;
      const gk = Math.floor(t * 24);
      const span = w + 300;
      const pkFwd = (((t * 140) % span) + span) % span - 150;
      const pkBack = (((-t * 140) % span) + span) % span - 150;

      // Positions and alpha are computed per particle, then drawn in a few batches
      // (alpha quantised to 16 levels × 2 colours) instead of one fillStyle per particle.
      for (let i = 0; i < pts.length; i++) {
        const P = pts[i];
        if (P.rank > densityRef.current) {
          bucket[i] = -1;
          continue;
        }
        const xr = (((P.x + t * P.dr) % 1) + 1) % 1;
        const x = xr * w;
        const phs = x * P.fr + t * P.s + P.ph0;
        const par = (mx * 14 * (P.bi + 1)) / 6;
        const gy = glitch && (gk + P.bi) % 3 === 0 ? ((gk * 7 + P.bi * 13) % 11) - 5 : 0;
        const sn = Math.sin(phs);
        const y = P.by * h + sn * P.amp + Math.sin(phs * 2.3 + 1.3) * P.amp * 0.25 + P.off + P.jy + par + gy;
        const crest = (sn + 1) / 2;
        const twk = 0.6 + 0.4 * Math.sin(t * 2 + P.tw);
        const d = (x - (P.s > 0 ? pkFwd : pkBack)) / 110;
        const pulse = Math.exp(-d * d);
        const edge = 1 - Math.min(1, Math.abs(P.off) / 14);
        let alpha = (0.06 + crest * 0.22 + pulse * 0.45) * twk * (0.5 + edge * 0.5) + (glitch ? 0.08 : 0);
        const bright = pulse > 0.4;
        if (bright) alpha = Math.min(alpha, 0.9);
        alpha = Math.min(alpha, 1);
        xs[i] = x;
        ys[i] = y;
        ss[i] = P.sz + crest * 0.6 + pulse * 0.9;
        const lvl = Math.min(ALPHA_LEVELS - 1, Math.round(alpha * (ALPHA_LEVELS - 1)));
        bucket[i] = (bright ? ALPHA_LEVELS : 0) + lvl;
      }
      for (let b = 0; b < ALPHA_LEVELS * 2; b++) {
        const lvl = b % ALPHA_LEVELS;
        if (lvl === 0) continue;
        ctx.globalAlpha = lvl / (ALPHA_LEVELS - 1);
        ctx.fillStyle = b >= ALPHA_LEVELS ? "rgb(134,239,172)" : "rgb(34,197,94)";
        ctx.beginPath();
        for (let i = 0; i < pts.length; i++) {
          if (bucket[i] === b) ctx.rect(xs[i], ys[i], ss[i], ss[i]);
        }
        ctx.fill();
      }
      ctx.globalAlpha = 1;
    };

    const tick = (ts: number) => {
      raf = requestAnimationFrame(tick);
      const dt = lastT ? ts - lastT : 0;
      lastT = ts;
      // A long gap (tab switch, debugger) says nothing about the drawing cost.
      if (dt > 0 && dt < 250) {
        probeFrames += 1;
        probeTime += dt;
        if (probeTime >= 2000) {
          const fps = (probeFrames * 1000) / probeTime;
          if (warmedUp && fps < TARGET_FPS && densityRef.current > MIN_DENSITY) {
            densityRef.current = Math.max(MIN_DENSITY, densityRef.current * 0.8);
          }
          const density = densityRef.current;
          (window as unknown as { __vigiliaBg?: object }).__vigiliaBg = {
            fps: Math.round(fps * 10) / 10,
            density: Math.round(density * 100) / 100,
            particles: Math.round(pts.length * density),
          };
          probeFrames = 0;
          probeTime = 0;
          warmedUp = true;
        }
      }
      mx += (mxTarget - mx) * 0.05;
      draw(ts);
    };

    const animate = enabled && !paused && !reduce;
    // A paused background keeps the current moment; a disabled or reduced-motion one shows t = 0.
    const stillTime = () => (enabled && !reduce ? performance.now() : 0);
    const start = () => {
      if (raf || !animate || document.hidden) return;
      lastT = 0;
      probeFrames = 0;
      probeTime = 0;
      warmedUp = false;
      raf = requestAnimationFrame(tick);
    };
    const stop = () => {
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
    };

    const onResize = () => {
      resize();
      if (!raf) draw(stillTime());
    };
    const onVisibility = () => (document.hidden ? stop() : start());
    const onMouse = (e: MouseEvent) => {
      mxTarget = e.clientX / Math.max(1, window.innerWidth) - 0.5;
    };
    const onReduceChange = () => {
      reduce = reduceMq.matches;
      stop();
      if (reduce || !enabled || paused) draw(stillTime());
      else start();
    };

    resize();
    draw(stillTime());
    start();
    window.addEventListener("resize", onResize);
    document.addEventListener("visibilitychange", onVisibility);
    if (animate) window.addEventListener("mousemove", onMouse, { passive: true });
    reduceMq.addEventListener("change", onReduceChange);
    return () => {
      stop();
      window.removeEventListener("resize", onResize);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("mousemove", onMouse);
      reduceMq.removeEventListener("change", onReduceChange);
    };
  }, [enabled, paused]);

  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-[#050807]">
      <canvas ref={canvasRef} className="absolute inset-0 block" />
      {/* Dark spot behind the content: the waves stay visible at the edges, not under the numbers. */}
      <div
        className="absolute inset-0"
        style={{
          background:
            "radial-gradient(ellipse 60% 55% at 50% 52%, rgba(5,8,7,0.85), rgba(5,8,7,0) 75%)",
        }}
      />
    </div>
  );
};
