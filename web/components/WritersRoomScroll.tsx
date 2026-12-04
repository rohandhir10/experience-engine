"use client";

import { useEffect, useRef, useState, useMemo } from "react";
import { ScrollCharacter } from "./ScrollCharacter";

// Omniscient Reader's Viewpoint (전지적 독자 시점) — opening line.
// 마지막 독자 means "the final reader, the one who reached the end" —
// not simply "the most recent reader" as a literal English rendering implies.
// The whole story hinges on him being the ONLY person who ever finished it.
const EXAMPLE = {
  original: "나는 그 소설의 마지막 독자였다.",
  source: "Omniscient Reader's Viewpoint",
  lang: "Korean",
  literal: '"I was the last reader of that novel."',
  rewrites: [
    "Only I ever read it to the end.",
    "Of everyone who started that story, I alone reached the last page.",
    "No one else made it to the final word. Just me.",
    "The novel had one reader who stayed — and that was me.",
    "That novel had exactly one reader who stayed until the last word.",
  ],
  winnerIdx: 4,
  reason:
    "마지막 독자 (last reader) implies finality, not recency — his solitude as a reader is the entire premise. The adapted line makes that solitude the subject, not an afterthought.",
};

// Deterministic glyph field (no Math.random — avoids hydration mismatch).
// Each entry: char from the source text + neighbouring vocab, fixed position
// in % coordinates, font size, animation duration, negative start delay, and
// opacity (--glyph-op CSS var so the keyframe can reference it).
const GLYPHS = [
  { char: "나", x:  8, y: 15, size: 18, dur: 28, delay:   0, op: 0.040 },
  { char: "는", x: 22, y: 72, size: 24, dur: 32, delay:  -8, op: 0.048 },
  { char: "그", x: 38, y: 38, size: 14, dur: 25, delay:  -4, op: 0.032 },
  { char: "소", x: 55, y: 88, size: 20, dur: 36, delay: -12, op: 0.055 },
  { char: "설", x: 70, y: 25, size: 16, dur: 29, delay:  -6, op: 0.038 },
  { char: "의", x: 85, y: 60, size: 22, dur: 33, delay: -15, op: 0.045 },
  { char: "마", x: 15, y: 50, size: 26, dur: 40, delay: -20, op: 0.030 },
  { char: "지", x: 32, y: 82, size: 12, dur: 22, delay:  -3, op: 0.060 },
  { char: "막", x: 48, y: 10, size: 30, dur: 45, delay: -18, op: 0.025 },
  { char: "독", x: 62, y: 45, size: 18, dur: 31, delay:  -9, op: 0.050 },
  { char: "자", x: 78, y: 70, size: 14, dur: 27, delay:  -5, op: 0.038 },
  { char: "였", x: 93, y: 32, size: 20, dur: 38, delay: -14, op: 0.055 },
  { char: "다", x:  5, y: 90, size: 16, dur: 24, delay: -11, op: 0.032 },
  { char: "번", x: 42, y: 55, size: 24, dur: 35, delay:  -7, op: 0.050 },
  { char: "역", x: 58, y: 20, size: 28, dur: 42, delay: -22, op: 0.025 },
  { char: "하", x: 75, y: 85, size: 15, dur: 26, delay:  -2, op: 0.062 },
  { char: "느", x: 90, y: 48, size: 19, dur: 30, delay: -16, op: 0.040 },
  { char: "낌", x: 25, y: 35, size: 22, dur: 37, delay: -13, op: 0.048 },
  { char: "전", x: 50, y: 65, size: 16, dur: 23, delay:  -1, op: 0.035 },
  { char: "지", x: 10, y: 30, size: 20, dur: 44, delay: -17, op: 0.030 },
  { char: "적", x: 88, y: 78, size: 13, dur: 33, delay: -10, op: 0.042 },
  { char: "시", x: 65, y: 55, size: 17, dur: 28, delay:  -4, op: 0.038 },
  { char: "점", x: 35, y: 20, size: 25, dur: 39, delay: -19, op: 0.028 },
  { char: "끝", x: 18, y: 68, size: 21, dur: 34, delay:  -8, op: 0.045 },
] as const;

function lerp(a: number, b: number, t: number) {
  return a + (b - a) * Math.max(0, Math.min(1, t));
}
function mapRange(v: number, inMin: number, inMax: number) {
  return Math.max(0, Math.min(1, (v - inMin) / (inMax - inMin)));
}
function easeOutCubic(t: number) {
  return 1 - Math.pow(1 - t, 3);
}

export function WritersRoomScroll() {
  const scrollRef   = useRef<HTMLDivElement>(null);
  const stickyRef   = useRef<HTMLDivElement>(null);
  const [progress, setProgress] = useState(0);
  const [reduced, setReduced]   = useState(false);

  // ── Typewriter ──────────────────────────────────────────────────────────
  const [charCounts, setCharCounts] = useState<number[]>(
    EXAMPLE.rewrites.map(() => 0)
  );
  const charRef      = useRef(EXAMPLE.rewrites.map(() => 0));
  const timerRef     = useRef<(ReturnType<typeof setInterval> | null)[]>(
    EXAMPLE.rewrites.map(() => null)
  );
  const startedRef   = useRef(EXAMPLE.rewrites.map(() => false));

  // ── Strikethrough ────────────────────────────────────────────────────────
  const [strikeWidths, setStrikeWidths] = useState<number[]>(
    EXAMPLE.rewrites.map(() => 0)
  );
  const judgeTriggered = useRef(false);

  // ── Winner shimmer ───────────────────────────────────────────────────────
  const [shimmerFired, setShimmerFired] = useState(false);

  // ── Cursor glow ──────────────────────────────────────────────────────────
  const [glow, setGlow] = useState({ x: 0, y: 0, on: false });

  useEffect(() => {
    setReduced(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }, []);

  // Scroll tracking
  useEffect(() => {
    if (reduced) return;
    const onScroll = () => {
      const el = scrollRef.current;
      if (!el) return;
      const rect      = el.getBoundingClientRect();
      const scrollable = el.offsetHeight - window.innerHeight;
      if (scrollable <= 0) return;
      setProgress(Math.max(0, Math.min(1, -rect.top / scrollable)));
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener("scroll", onScroll);
  }, [reduced]);

  // Cursor glow — track pointer inside the sticky viewport
  useEffect(() => {
    const el = stickyRef.current;
    if (!el || reduced) return;
    const onMove = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      setGlow({ x: e.clientX - r.left, y: e.clientY - r.top, on: true });
    };
    const onLeave = () => setGlow(g => ({ ...g, on: false }));
    el.addEventListener("pointermove", onMove as EventListener);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointermove", onMove as EventListener);
      el.removeEventListener("pointerleave", onLeave);
    };
  }, [reduced]);

  // Typewriter — start each rewrite when it scrolls into view
  useEffect(() => {
    if (reduced) return;
    EXAMPLE.rewrites.forEach((rewrite, i) => {
      const alpha = mapRange(progress, 0.38 + i * 0.045, 0.40 + i * 0.045);
      if (alpha > 0.3 && !startedRef.current[i]) {
        startedRef.current[i] = true;
        charRef.current[i] = 0;
        const timer = setInterval(() => {
          charRef.current[i] = Math.min(
            charRef.current[i] + 2,
            rewrite.length
          );
          setCharCounts([...charRef.current]);
          if (charRef.current[i] >= rewrite.length) {
            clearInterval(timer);
            timerRef.current[i] = null;
          }
        }, 20);
        timerRef.current[i] = timer;
      }
    });
  }, [progress, reduced]);

  // Winner shimmer — fires once when judge mode solidifies
  useEffect(() => {
    if (reduced) return;
    const judgeAlpha = mapRange(progress, 0.62, 0.72);
    if (judgeAlpha > 0.6 && !shimmerFired) {
      setShimmerFired(true);
    }
  }, [progress, reduced, shimmerFired]);

  // Strikethrough — animate all losers when Judge mode unlocks
  useEffect(() => {
    if (reduced) return;
    const judgeAlpha = mapRange(progress, 0.62, 0.72);
    if (judgeAlpha > 0.3 && !judgeTriggered.current) {
      judgeTriggered.current = true;
      EXAMPLE.rewrites.forEach((_, i) => {
        if (i === EXAMPLE.winnerIdx) return;
        const loserOrder = i < EXAMPLE.winnerIdx ? i : i - 1;
        setTimeout(() => {
          const start    = performance.now();
          const duration = 380;
          const tick = (now: number) => {
            const t = easeOutCubic(Math.min(1, (now - start) / duration));
            setStrikeWidths(prev => {
              const next = [...prev];
              next[i] = t * 100;
              return next;
            });
            if (t < 1) requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        }, loserOrder * 130);
      });
    }
  }, [progress, reduced]);

  // Cleanup intervals on unmount
  useEffect(() => {
    return () => {
      timerRef.current.forEach(t => t && clearInterval(t));
    };
  }, []);

  const p              = progress;
  const origAlpha      = mapRange(p, 0.05, 0.18);
  const literalAlpha   = mapRange(p, 0.22, 0.34);
  const rewriteAlpha   = (i: number) => mapRange(p, 0.38 + i * 0.045, 0.40 + i * 0.045);
  const judgeAlpha     = mapRange(p, 0.62, 0.72);
  const rewritesVisible = p < 0.80;

  // Final stage
  const beforeAfterAlpha = mapRange(p, 0.82, 0.92);
  const reasonAlpha      = mapRange(p, 0.88, 0.96);
  const ctaAlpha         = mapRange(p, 0.93, 1.0);

  if (reduced) return <StaticSummary />;

  return (
    <div ref={scrollRef} style={{ height: "500vh" }} className="relative">
      <div
        ref={stickyRef}
        className="sticky top-0 h-screen overflow-hidden bg-[#0d0b09] flex flex-col items-center justify-center px-6"
      >
        {/* ── Cursor glow ──────────────────────────────────────────────── */}
        <div
          className="pointer-events-none absolute inset-0 transition-opacity duration-700"
          style={{
            opacity: glow.on ? 1 : 0,
            background: `radial-gradient(700px circle at ${glow.x}px ${glow.y}px, rgba(184,86,46,0.10), transparent 65%)`,
          }}
        />

        {/* ── Drifting glyph field ─────────────────────────────────────── */}
        <div className="pointer-events-none absolute inset-0 overflow-hidden select-none" aria-hidden>
          {GLYPHS.map((g, i) => (
            <span
              key={i}
              className="absolute font-serif leading-none"
              style={{
                left: `${g.x}%`,
                top:  `${g.y}%`,
                fontSize: `${g.size}px`,
                color: "white",
                ["--glyph-op" as string]: g.op,
                animation: `${i % 2 === 0 ? "glyph-drift-slow" : "glyph-drift-fast"} ${g.dur}s ease-in-out ${g.delay}s infinite`,
                opacity: g.op,
              }}
            >
              {g.char}
            </span>
          ))}
        </div>

        {/* ── Scroll hint ───────────────────────────────────────────────── */}
        <p
          className="absolute top-8 left-1/2 -translate-x-1/2 text-[11px] tracking-widest uppercase text-white/30 transition-opacity duration-700 pointer-events-none"
          style={{ opacity: lerp(1, 0, mapRange(p, 0.04, 0.12)) }}
        >
          Scroll to watch it work
        </p>

        {/* ── Stage label ───────────────────────────────────────────────── */}
        <p
          className="absolute top-8 right-8 text-[10px] tracking-widest uppercase text-white/25 transition-all duration-500"
          style={{ opacity: Math.max(origAlpha, 0.001) }}
        >
          {p < 0.36 ? "Original" : p < 0.62 ? "Writers' Room" : p < 0.80 ? "The Judge" : "Result"}
        </p>

        {/* ── Main content ─────────────────────────────────────────────── */}
        <div className="relative z-10 w-full max-w-2xl mx-auto flex flex-col items-center gap-6">

          {/* Original */}
          <div
            className="text-center transition-all duration-700"
            style={{ opacity: origAlpha, transform: `translateY(${lerp(16, 0, origAlpha)}px)` }}
          >
            <p className="text-[10px] tracking-widest uppercase text-white/35 mb-2">{EXAMPLE.lang}</p>
            <div className="relative inline-block">
              <p className="font-serif text-3xl sm:text-4xl text-white leading-snug">
                {EXAMPLE.original}
              </p>
              {/* Ink-stroke underline — draws itself in once origAlpha crosses threshold */}
              {origAlpha > 0.5 && (
                <svg
                  aria-hidden
                  className="pointer-events-none absolute -bottom-2 left-0 w-full overflow-visible"
                  viewBox="0 0 300 10"
                  preserveAspectRatio="none"
                  height="10"
                >
                  <path
                    d="M2,6 C40,3 90,8 150,5.5 C210,3 260,7.5 298,5"
                    fill="none"
                    stroke="rgb(184,86,46)"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    pathLength="200"
                    className="animate-draw-underline"
                    style={{ opacity: 0.7 }}
                  />
                </svg>
              )}
            </div>
            <p className="mt-3 text-[10px] text-white/22 italic">{EXAMPLE.source}</p>
          </div>

          {/* Literal anchor */}
          <div
            className="text-center transition-all duration-700"
            style={{ opacity: literalAlpha, transform: `translateY(${lerp(14, 0, literalAlpha)}px)` }}
          >
            <p className="text-[10px] tracking-widest uppercase text-white/35 mb-2">Literal anchor</p>
            <p className="text-[15px] text-white/70 italic">{EXAMPLE.literal}</p>
          </div>

          {/* Rewrites */}
          {rewritesVisible && (
            <div className="w-full max-w-xl mx-auto flex flex-col gap-2">
              <p
                className="text-[10px] tracking-widest uppercase text-white/35 text-center mb-1 transition-opacity duration-500"
                style={{ opacity: mapRange(p, 0.36, 0.42) }}
              >
                5 rewrites
              </p>
              {EXAMPLE.rewrites.map((rewrite, i) => {
                const a         = rewriteAlpha(i);
                const isWinner  = i === EXAMPLE.winnerIdx;
                const judgeOn   = judgeAlpha > 0.4;
                const highlight = judgeOn && isWinner;
                const dimmed    = judgeOn && !isWinner;
                const dimAmt    = lerp(1, 0.22, mapRange(p, 0.68, 0.78));

                return (
                  <div
                    key={i}
                    className="relative flex items-start gap-3 rounded-lg px-4 py-2.5 transition-all duration-500"
                    style={{
                      opacity: a * (dimmed ? dimAmt : 1),
                      transform: `translateY(${lerp(10, 0, a)}px)`,
                      background: highlight
                        ? `rgba(184,86,46,${mapRange(p, 0.68, 0.78) * 0.18})`
                        : "transparent",
                      borderWidth: "1px",
                      borderStyle: "solid",
                      borderColor: highlight
                        ? `rgba(184,86,46,${mapRange(p, 0.68, 0.78) * 0.5})`
                        : "transparent",
                    }}
                  >
                    <span className="mt-0.5 shrink-0 text-[11px] text-white/25 w-4">{i + 1}</span>

                    {/* Typewriter text */}
                    <p
                      className="text-[13px] leading-relaxed transition-colors duration-500 relative"
                      style={{ color: highlight ? "rgba(255,255,255,0.95)" : "rgba(255,255,255,0.58)" }}
                    >
                      {rewrite.slice(0, charCounts[i])}
                      {charCounts[i] > 0 && charCounts[i] < rewrite.length && (
                        <span className="animate-pulse ml-px opacity-70">▎</span>
                      )}
                    </p>

                    {/* Strikethrough for losers */}
                    {!isWinner && (
                      <div
                        className="pointer-events-none absolute top-1/2 -translate-y-1/2"
                        style={{
                          left: "2.5rem",
                          right: "1rem",
                          height: "1px",
                          background: "rgba(210,55,55,0.65)",
                          transformOrigin: "left center",
                          transform: `translateY(-50%) scaleX(${strikeWidths[i] / 100})`,
                          width: `${strikeWidths[i]}%`,
                        }}
                      />
                    )}

                    {/* Winner shimmer sweep */}
                    {isWinner && shimmerFired && (
                      <div
                        aria-hidden
                        className="pointer-events-none absolute inset-0 rounded-lg overflow-hidden"
                      >
                        <div
                          className="absolute inset-y-0 w-1/3 animate-shimmer-sweep"
                          style={{
                            background: "linear-gradient(90deg, transparent, rgba(255,255,255,0.12), transparent)",
                          }}
                        />
                      </div>
                    )}

                    {/* Judge score */}
                    {judgeAlpha > 0.1 && (
                      <span
                        className="ml-auto shrink-0 text-[11px] font-mono transition-all duration-500"
                        style={{
                          opacity: judgeAlpha,
                          color: isWinner ? "rgb(184,86,46)" : "rgba(255,255,255,0.28)",
                        }}
                      >
                        {isWinner
                          ? "✓ best"
                          : ["6.1", "7.3", "7.8", "8.2"][i < EXAMPLE.winnerIdx ? i : i - 1]}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {/* ── Final stage: Before / After + CTA ────────────────────── */}
          {!rewritesVisible && (
            <div className="w-full flex flex-col items-center gap-5">

              {/* Before → After split */}
              <div
                className="w-full grid grid-cols-2 gap-3 transition-all duration-700"
                style={{
                  opacity: beforeAfterAlpha,
                  transform: `translateY(${lerp(24, 0, beforeAfterAlpha)}px)`,
                }}
              >
                {/* Source */}
                <div className="flex flex-col rounded-xl border border-white/[0.07] bg-white/[0.025] px-5 py-4 gap-2">
                  <p className="text-[9px] tracking-widest uppercase text-white/28">Source</p>
                  <p className="font-serif text-xl text-white/65 leading-snug">{EXAMPLE.original}</p>
                  <p className="text-[10px] text-white/22 italic mt-auto pt-2">{EXAMPLE.source}</p>
                  <p className="text-[11.5px] text-white/35 italic">{EXAMPLE.literal}</p>
                </div>

                {/* Adapted */}
                <div className="flex flex-col rounded-xl border border-[rgba(184,86,46,0.35)] bg-[rgba(184,86,46,0.07)] px-5 py-4 gap-2">
                  <p className="text-[9px] tracking-widest uppercase text-[rgb(184,86,46)] opacity-80">Adapted</p>
                  <p className="font-serif text-xl text-white leading-snug">
                    {EXAMPLE.rewrites[EXAMPLE.winnerIdx]}
                  </p>
                </div>
              </div>

              {/* Why card */}
              <div
                className="max-w-sm mx-auto rounded-lg border border-white/[0.07] bg-white/[0.03] px-4 py-3 text-center transition-all duration-700"
                style={{
                  opacity: reasonAlpha,
                  transform: `translateY(${lerp(10, 0, reasonAlpha)}px)`,
                }}
              >
                <p className="text-[9px] tracking-widest uppercase text-white/28 mb-1.5">Why this line</p>
                <p className="text-[12px] leading-relaxed text-white/55">{EXAMPLE.reason}</p>
              </div>

              {/* CTA */}
              <div
                className="transition-all duration-700"
                style={{
                  opacity: ctaAlpha,
                  transform: `translateY(${lerp(10, 0, ctaAlpha)}px)`,
                }}
              >
                <a
                  href="/sign-up"
                  className="inline-flex items-center gap-2 rounded-full bg-[rgb(184,86,46)] px-7 py-3 text-[13px] font-medium text-white hover:bg-[rgb(200,96,54)] transition-colors duration-200"
                >
                  Try it with your content
                  <span aria-hidden>→</span>
                </a>
              </div>
            </div>
          )}
        </div>

        {/* ── Reader character — appears after original is fully visible ── */}
        <div
          className="pointer-events-none absolute bottom-20 right-6 transition-all duration-1000"
          style={{
            opacity: mapRange(p, 0.20, 0.38),
            transform: `translateY(${lerp(20, 0, mapRange(p, 0.20, 0.38))}px)`,
          }}
        >
          <ScrollCharacter />
        </div>

        {/* ── Progress dots ─────────────────────────────────────────────── */}
        <div className="absolute bottom-8 left-1/2 -translate-x-1/2 flex gap-2">
          {[0.1, 0.3, 0.5, 0.75, 0.88, 0.97].map((threshold, i) => (
            <div
              key={i}
              className="h-1 rounded-full transition-all duration-500"
              style={{
                width: p >= threshold ? "20px" : "6px",
                background: p >= threshold ? "rgb(184,86,46)" : "rgba(255,255,255,0.18)",
              }}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

function StaticSummary() {
  return (
    <div className="bg-[#0d0b09] py-20 px-6 flex flex-col items-center gap-6">
      <div className="w-full max-w-2xl grid grid-cols-2 gap-3">
        <div className="rounded-xl border border-white/[0.07] bg-white/[0.025] px-5 py-4">
          <p className="text-[9px] tracking-widest uppercase text-white/28 mb-2">Source</p>
          <p className="font-serif text-xl text-white/65 leading-snug">{EXAMPLE.original}</p>
          <p className="text-[10px] text-white/22 italic mt-2">{EXAMPLE.source}</p>
        </div>
        <div className="rounded-xl border border-[rgba(184,86,46,0.35)] bg-[rgba(184,86,46,0.07)] px-5 py-4">
          <p className="text-[9px] tracking-widest uppercase text-[rgb(184,86,46)] opacity-80 mb-2">Adapted</p>
          <p className="font-serif text-xl text-white leading-snug">{EXAMPLE.rewrites[EXAMPLE.winnerIdx]}</p>
        </div>
      </div>
      <a
        href="/sign-up"
        className="inline-flex items-center gap-2 rounded-full bg-[rgb(184,86,46)] px-7 py-3 text-[13px] font-medium text-white"
      >
        Try it with your content <span aria-hidden>→</span>
      </a>
    </div>
  );
}
