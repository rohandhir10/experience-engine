"use client";

import { useEffect, useState } from "react";
import { Logo } from "./Logo";

// Shown ONLY when the caller has no real progress yet to report (before
// the first poll response lands, or on a page - the share pages, the
// dashboard - that isn't tracking a job at all). These messages are
// scripted, not measured against real backend progress - the point
// isn't literal accuracy, it's making the wait feel like it's doing
// something specific instead of nothing. The last message holds
// indefinitely if the real call runs long. Once real `progress` is
// passed in, it replaces these outright - real status beats a guess.
const STATUSES = [
  "Understanding the song…",
  "Finding what gets lost in translation…",
  "Preserving the writer's voice…",
  "Almost there…",
];

// Source / target glyph pairs that visually "morph" in the animation.
// Each pair shows the original character alongside the adapted English letter
// to reinforce the translation metaphor.
const MORPH_PAIRS = [
  { from: "나",  to: "I"    },
  { from: "소",  to: "S"    },
  { from: "설",  to: "N"    },
  { from: "독",  to: "R"    },
  { from: "자",  to: "E"    },
  { from: "마",  to: "A"    },
  { from: "다",  to: "D"    },
];

const STEP_MS  = 3200;
const MORPH_MS = 1600; // how often the glyph pair cycles

export function LoadingScreen({
  progress,
}: {
  // lib/useAdaptSubmit.ts's SongAdaptProgress - only its `message` is
  // shown (the count is already folded into that text server-side, e.g.
  // "Section 2/5: adapting…" - server/main.py::_run_adaptation). Omit
  // entirely for a caller with no job to report against.
  progress?: { message: string } | null;
} = {}) {
  const [step,      setStep]      = useState(0);
  const [morphIdx,  setMorphIdx]  = useState(0);
  const [morphPhase, setMorphPhase] = useState<"source" | "target">("source");

  // Status text cycling
  useEffect(() => {
    if (progress) return;
    if (step >= STATUSES.length - 1) return;
    const timer = setTimeout(() => setStep((s) => s + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [step, progress]);

  // Glyph morph cycling: source → target → next pair
  useEffect(() => {
    const timer = setInterval(() => {
      setMorphPhase(prev => {
        if (prev === "source") return "target";
        // advance to next pair when returning to source
        setMorphIdx(i => (i + 1) % MORPH_PAIRS.length);
        return "source";
      });
    }, MORPH_MS);
    return () => clearInterval(timer);
  }, []);

  const message = progress?.message ?? STATUSES[step];
  const { from, to } = MORPH_PAIRS[morphIdx];

  return (
    <main className="flex min-h-screen flex-col items-center justify-center px-6">
      <div className="fixed left-6 top-6 sm:left-10 sm:top-10">
        <Logo />
      </div>

      <div
        className="flex flex-col items-center gap-8 text-center"
        role="status"
        aria-live="polite"
      >
        {/* Visual: glyph morph animation */}
        <div className="relative flex h-20 w-40 items-center justify-center select-none" aria-hidden>
          {/* Orbiting ring */}
          <div className="absolute inset-0 flex items-center justify-center">
            <div
              className="h-16 w-16 rounded-full border border-ink/8 dark:border-ink-dark/8 animate-spin"
              style={{ animationDuration: "8s" }}
            />
          </div>
          <div className="absolute inset-0 flex items-center justify-center">
            <div
              className="h-12 w-12 rounded-full border border-ink/5 dark:border-ink-dark/5 animate-spin"
              style={{ animationDuration: "5s", animationDirection: "reverse" }}
            />
          </div>

          {/* Source glyph (Korean) */}
          <span
            key={`src-${morphIdx}`}
            className="absolute font-serif text-4xl text-ink/60 dark:text-ink-dark/60"
            style={{
              animation: morphPhase === "source"
                ? "morph-in 0.6s cubic-bezier(0.16,1,0.3,1) forwards"
                : "morph-out 0.6s cubic-bezier(0.4,0,1,1) forwards",
              left: "50%",
              transform: "translateX(-75%)",
            }}
          >
            {from}
          </span>

          {/* Arrow */}
          <span
            className="absolute text-[10px] text-ink/20 dark:text-ink-dark/20 transition-opacity duration-500"
            style={{ opacity: 0.6 }}
          >
            →
          </span>

          {/* Target glyph (Latin) */}
          <span
            key={`tgt-${morphIdx}`}
            className="absolute font-serif text-4xl text-ink/40 dark:text-ink-dark/40"
            style={{
              animation: morphPhase === "target"
                ? "morph-in 0.6s cubic-bezier(0.16,1,0.3,1) forwards"
                : "morph-out 0.6s cubic-bezier(0.4,0,1,1) forwards",
              left: "50%",
              transform: "translateX(-25%)",
            }}
          >
            {to}
          </span>
        </div>

        <p
          key={message}
          className="animate-fade-up font-serif text-[1.35rem] text-ink/78 dark:text-ink-dark/78"
        >
          {message}
        </p>

        {!progress && (
          <div className="flex items-center gap-1.5" aria-hidden>
            {STATUSES.map((_, i) => (
              <span
                key={i}
                className={`h-1 w-1 rounded-full transition-colors duration-300 ${
                  i <= step
                    ? "bg-ink/50 dark:bg-ink-dark/50"
                    : "bg-ink/15 dark:bg-ink-dark/15"
                }`}
              />
            ))}
          </div>
        )}
      </div>
    </main>
  );
}
