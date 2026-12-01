"use client";

import { useEffect, useRef, useState } from "react";

// Scroll-driven "Writers' Room in action" section.
// 500vh tall; inner content is sticky. As the user scrolls through the
// 400vh of travel, five stages play out:
//   0  → original lyric appears
//   1  → literal anchor drops in
//   2  → five rewrites fire in one by one
//   3  → Judge scores each; winner highlighted
//   4  → winner rises and the reason surfaces
//
// Falls back to a static summary at reduced-motion or when the section
// hasn't been reached yet.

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

function lerp(a: number, b: number, t: number) {
  return a + (b - a) * Math.max(0, Math.min(1, t));
}

function mapRange(v: number, inMin: number, inMax: number) {
  return Math.max(0, Math.min(1, (v - inMin) / (inMax - inMin)));
}

export function WritersRoomScroll() {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [progress, setProgress] = useState(0);
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    setReduced(window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }, []);

  useEffect(() => {
    if (reduced) return;
    const onScroll = () => {
      const el = scrollRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      const scrollable = el.offsetHeight - window.innerHeight;
      if (scrollable <= 0) return;
      setProgress(Math.max(0, Math.min(1, -rect.top / scrollable)));
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener("scroll", onScroll);
  }, [reduced]);

  // Stage thresholds
  const p = progress;
  const origAlpha   = mapRange(p, 0.05, 0.18);
  const literalAlpha = mapRange(p, 0.22, 0.34);
  const rewriteAlpha = (i: number) => mapRange(p, 0.38 + i * 0.045, 0.40 + i * 0.045);
  const judgeAlpha  = mapRange(p, 0.62, 0.72);
  const winnerBig   = mapRange(p, 0.82, 0.92);
  const reasonAlpha = mapRange(p, 0.88, 0.96);

  // After winner rises, collapse rewrites
  const rewritesVisible = p < 0.80;

  if (reduced) return <StaticSummary />;

  return (
    <div ref={scrollRef} style={{ height: "500vh" }} className="relative">
      {/* Sticky viewport */}
      <div className="sticky top-0 h-screen overflow-hidden bg-[#0d0b09] flex flex-col items-center justify-center px-6">

        {/* Scroll-hint fades out once things start appearing */}
        <p
          className="absolute top-8 left-1/2 -translate-x-1/2 text-[11px] tracking-widest uppercase text-white/30 transition-opacity duration-700"
          style={{ opacity: lerp(1, 0, mapRange(p, 0.04, 0.12)) }}
        >
          Scroll to watch it work
        </p>

        {/* Stage label */}
        <div className="absolute top-8 right-8 text-right">
          <p
            className="text-[10px] tracking-widest uppercase text-white/25 transition-all duration-500"
            style={{ opacity: Math.max(origAlpha, 0.001) }}
          >
            {p < 0.36 ? "Original" : p < 0.62 ? "Writers' Room" : p < 0.82 ? "The Judge" : "Result"}
          </p>
        </div>

        <div className="w-full max-w-xl mx-auto flex flex-col items-center gap-6">

          {/* ── Original ── */}
          <div
            className="text-center transition-all duration-700"
            style={{
              opacity: origAlpha,
              transform: `translateY(${lerp(16, 0, origAlpha)}px)`,
            }}
          >
            <p className="text-[10px] tracking-widest uppercase text-white/35 mb-2">{EXAMPLE.lang}</p>
            <p className="font-serif text-3xl sm:text-4xl text-white leading-snug">
              {EXAMPLE.original}
            </p>
            <p className="mt-2 text-[10px] text-white/22 italic">{EXAMPLE.source}</p>
          </div>

          {/* ── Literal anchor ── */}
          <div
            className="text-center transition-all duration-700"
            style={{
              opacity: literalAlpha,
              transform: `translateY(${lerp(14, 0, literalAlpha)}px)`,
            }}
          >
            <p className="text-[10px] tracking-widest uppercase text-white/35 mb-2">Literal anchor</p>
            <p className="text-[15px] text-white/70 italic">{EXAMPLE.literal}</p>
          </div>

          {/* ── Rewrites ── */}
          {rewritesVisible && (
            <div className="w-full flex flex-col gap-2 transition-opacity duration-500" style={{ opacity: rewritesVisible ? 1 : 0 }}>
              <p
                className="text-[10px] tracking-widest uppercase text-white/35 text-center transition-opacity duration-500 mb-1"
                style={{ opacity: mapRange(p, 0.36, 0.42) }}
              >
                5 rewrites
              </p>
              {EXAMPLE.rewrites.map((r, i) => {
                const a = rewriteAlpha(i);
                const isWinner = i === EXAMPLE.winnerIdx;
                const judgeHighlight = judgeAlpha > 0.4 && isWinner;
                return (
                  <div
                    key={i}
                    className="flex items-start gap-3 rounded-lg px-4 py-2.5 transition-all duration-500"
                    style={{
                      opacity: a * (judgeAlpha > 0.4 && !isWinner ? lerp(1, 0.28, mapRange(p, 0.68, 0.78)) : 1),
                      transform: `translateY(${lerp(10, 0, a)}px)`,
                      background: judgeHighlight
                        ? `rgba(184,86,46,${mapRange(p, 0.68, 0.78) * 0.18})`
                        : "transparent",
                      borderColor: judgeHighlight
                        ? `rgba(184,86,46,${mapRange(p, 0.68, 0.78) * 0.5})`
                        : "transparent",
                      borderWidth: "1px",
                      borderStyle: "solid",
                    }}
                  >
                    <span className="mt-0.5 shrink-0 text-[11px] text-white/25 w-4">{i + 1}</span>
                    <p
                      className="text-[13px] leading-relaxed transition-colors duration-500"
                      style={{ color: judgeHighlight ? "rgba(255,255,255,0.95)" : "rgba(255,255,255,0.58)" }}
                    >
                      {r}
                    </p>
                    {/* Judge score */}
                    {judgeAlpha > 0.1 && (
                      <span
                        className="ml-auto shrink-0 text-[11px] font-mono transition-all duration-500"
                        style={{
                          opacity: judgeAlpha,
                          color: isWinner ? "rgb(184,86,46)" : "rgba(255,255,255,0.3)",
                        }}
                      >
                        {isWinner ? "✓ best" : ["6.1", "7.3", "7.8", "8.2"][i < EXAMPLE.winnerIdx ? i : i - 1]}
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {/* ── Winner ── */}
          {!rewritesVisible && (
            <div
              className="text-center transition-all duration-700"
              style={{
                opacity: winnerBig,
                transform: `translateY(${lerp(20, 0, winnerBig)}px)`,
              }}
            >
              <p className="text-[10px] tracking-widest uppercase text-accent/80 mb-3">Adapted</p>
              <p className="font-serif text-2xl sm:text-3xl text-white leading-snug">
                {EXAMPLE.rewrites[EXAMPLE.winnerIdx]}
              </p>
              {/* Reason */}
              <div
                className="mt-5 max-w-sm mx-auto rounded-lg border border-white/[0.08] bg-white/[0.03] px-4 py-3 transition-all duration-700"
                style={{
                  opacity: reasonAlpha,
                  transform: `translateY(${lerp(10, 0, reasonAlpha)}px)`,
                }}
              >
                <p className="text-[10px] tracking-widest uppercase text-white/30 mb-1.5">Why this line</p>
                <p className="text-[12.5px] leading-relaxed text-white/62">{EXAMPLE.reason}</p>
              </div>
            </div>
          )}
        </div>

        {/* Progress dots */}
        <div className="absolute bottom-8 left-1/2 -translate-x-1/2 flex gap-2">
          {[0.1, 0.3, 0.5, 0.75, 0.9].map((threshold, i) => (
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
    <div className="bg-[#0d0b09] py-20 px-6 flex flex-col items-center gap-6 text-center">
      <p className="text-[10px] tracking-widest uppercase text-white/35">The Writers&apos; Room</p>
      <p className="font-serif text-2xl text-white max-w-sm leading-snug">
        {EXAMPLE.rewrites[EXAMPLE.winnerIdx]}
      </p>
      <p className="text-[12.5px] text-white/55 max-w-xs leading-relaxed">{EXAMPLE.reason}</p>
    </div>
  );
}
