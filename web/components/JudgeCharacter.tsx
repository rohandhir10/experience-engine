// The Judge — a small scholarly figure with round spectacles and one decisive
// index finger raised. Appears beside the "Castia" badge in ComparisonCard
// to visually anchor the "a Judge selected this line" mechanic.
// Pure SVG, no state, currentColor — works in light and dark mode.

export function JudgeCharacter({ size = 36 }: { size?: number }) {
  const scale = size / 44;
  return (
    <svg
      viewBox="0 0 44 60"
      width={44 * scale}
      height={60 * scale}
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden
      className="shrink-0"
    >
      {/* ── Hair: short neat academic cut ───────────────────────────────── */}
      <path
        d="M12 18 Q13 8 22 6 Q31 8 32 18"
        fill="currentColor" fillOpacity="0.13"
        stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round"
      />
      {/* Slight widow's peak */}
      <path d="M20 6 Q22 4 24 6" stroke="currentColor" strokeWidth="1" strokeLinecap="round" fill="none"/>

      {/* ── Head ────────────────────────────────────────────────────────── */}
      <ellipse
        cx="22" cy="19" rx="11" ry="12"
        fill="currentColor" fillOpacity="0.05"
        stroke="currentColor" strokeWidth="1.3"
      />

      {/* ── Round spectacles ────────────────────────────────────────────── */}
      {/* Left lens */}
      <circle cx="17" cy="18" r="3.8" stroke="currentColor" strokeWidth="1.1" fill="currentColor" fillOpacity="0.04"/>
      {/* Right lens */}
      <circle cx="27" cy="18" r="3.8" stroke="currentColor" strokeWidth="1.1" fill="currentColor" fillOpacity="0.04"/>
      {/* Bridge */}
      <line x1="20.8" y1="18" x2="23.2" y2="18" stroke="currentColor" strokeWidth="0.9"/>
      {/* Arms to ears */}
      <line x1="13.2" y1="17.5" x2="10"  y2="17" stroke="currentColor" strokeWidth="0.9"/>
      <line x1="30.8" y1="17.5" x2="34"  y2="17" stroke="currentColor" strokeWidth="0.9"/>

      {/* Eyes behind glasses — slight squint (evaluating) */}
      <line x1="15" y1="18" x2="19" y2="18" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.75"/>
      <line x1="25" y1="18" x2="29" y2="18" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.75"/>

      {/* Eyebrows — right one raised (the knowing look) */}
      <path d="M13.5 13 Q17 11.5 20.5 13" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.6" fill="none"/>
      <path d="M23.5 12 Q27 10.5 30.5 12.5" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.6" fill="none"/>

      {/* Nose */}
      <path d="M20.5 22.5 Q22 24 23.5 22.5" stroke="currentColor" strokeWidth="0.9" strokeLinecap="round" strokeOpacity="0.35" fill="none"/>

      {/* Mouth — small satisfied press, slight upward curve */}
      <path d="M18.5 27 Q22 29 25.5 27" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>

      {/* ── Neck ────────────────────────────────────────────────────────── */}
      <rect x="20" y="31" width="4" height="5" rx="1.5" fill="currentColor" fillOpacity="0.05" stroke="currentColor" strokeWidth="0.9" strokeOpacity="0.4"/>

      {/* ── Body: upright, academic robe silhouette ─────────────────────── */}
      <path
        d="M12 38 Q22 42 32 38 Q34 50 33 58 Q22 62 11 58 Q10 50 12 38Z"
        fill="currentColor" fillOpacity="0.04"
      />
      <path d="M12 38 Q9 48 10 58"  stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeOpacity="0.42" fill="none"/>
      <path d="M32 38 Q35 48 34 58" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeOpacity="0.42" fill="none"/>
      {/* Collar V */}
      <path d="M18 36 Q22 40 26 36" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.4" fill="none"/>

      {/* ── Left arm: at side, slightly bent, holding a small book ───────── */}
      <path d="M12 42 Q8  48 9  54"  stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeOpacity="0.45" fill="none"/>
      {/* Book in left hand */}
      <rect x="6" y="52" width="8" height="6" rx="1" stroke="currentColor" strokeWidth="1" strokeOpacity="0.5" fill="currentColor" fillOpacity="0.05"/>

      {/* ── Right arm: raised, decisive index finger pointing up ─────────── */}
      <path d="M32 42 Q37 36 40 28" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeOpacity="0.5" fill="none"/>
      {/* Index finger extended upward */}
      <path d="M40 28 Q41 23 40 18"  stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>
      {/* Curl of the other three fingers */}
      <path d="M40 28 Q43 27 43 30"  stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.4" fill="none"/>
      <path d="M40 28 Q43 30 42 33"  stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.35" fill="none"/>

      {/* ── Tiny checkmark floating near the fingertip ───────────────────── */}
      <path
        d="M37 14 L39.5 17 L44 10"
        stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" strokeLinejoin="round" strokeOpacity="0.5" fill="none"
      />
    </svg>
  );
}

// Compact bust variant: just the head + shoulders, used in tight spaces.
export function JudgeBust({ size = 28 }: { size?: number }) {
  const scale = size / 36;
  return (
    <svg
      viewBox="0 0 36 40"
      width={36 * scale}
      height={40 * scale}
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden
      className="shrink-0"
    >
      {/* Hair */}
      <path d="M9 16 Q10 7 18 5 Q26 7 27 16" fill="currentColor" fillOpacity="0.13" stroke="currentColor" strokeWidth="1.1" strokeLinejoin="round"/>
      {/* Head */}
      <ellipse cx="18" cy="17" rx="10" ry="11" fill="currentColor" fillOpacity="0.05" stroke="currentColor" strokeWidth="1.2"/>
      {/* Glasses */}
      <circle cx="13.5" cy="16.5" r="3.3" stroke="currentColor" strokeWidth="1" fill="currentColor" fillOpacity="0.04"/>
      <circle cx="22.5" cy="16.5" r="3.3" stroke="currentColor" strokeWidth="1" fill="currentColor" fillOpacity="0.04"/>
      <line x1="16.8" y1="16.5" x2="19.2" y2="16.5" stroke="currentColor" strokeWidth="0.9"/>
      <line x1="10.2" y1="16" x2="8" y2="15.5" stroke="currentColor" strokeWidth="0.9"/>
      <line x1="25.8" y1="16" x2="28" y2="15.5" stroke="currentColor" strokeWidth="0.9"/>
      {/* Squinting eyes */}
      <line x1="11.5" y1="16.5" x2="15.5" y2="16.5" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.72"/>
      <line x1="20.5" y1="16.5" x2="24.5" y2="16.5" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.72"/>
      {/* One brow raised */}
      <path d="M10.5 11.5 Q13.5 10 16.5 11.2" stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>
      <path d="M19.5 10.5 Q22.5 9 25.5 11"   stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>
      {/* Mouth */}
      <path d="M15 22.5 Q18 24.5 21 22.5" stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.5" fill="none"/>
      {/* Collar hints */}
      <path d="M8 32 Q14 29 18 31 Q22 29 28 32" stroke="currentColor" strokeWidth="1.1" strokeLinecap="round" strokeOpacity="0.35" fill="none"/>
    </svg>
  );
}
