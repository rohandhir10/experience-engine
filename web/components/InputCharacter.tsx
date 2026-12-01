// The Listener — appears in the empty textarea, disappears when lyrics are pasted.
// Seated cross-legged, chin resting on clasped hands, wide manga eyes looking
// up expectantly. A small ♪ drifts near their ear to signal "music."
// Drawn in currentColor so it adapts to light/dark mode without any extra logic.

export function InputCharacter({ visible }: { visible: boolean }) {
  return (
    <div
      aria-hidden
      className="pointer-events-none select-none transition-all duration-500"
      style={{
        opacity: visible ? 1 : 0,
        transform: visible ? "translateY(0) scale(1)" : "translateY(6px) scale(0.95)",
      }}
    >
      <svg
        viewBox="0 0 72 92"
        width="72"
        height="92"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="text-ink/32 dark:text-white/22"
        style={{
          animation: visible ? "input-char-bob 3.6s ease-in-out infinite" : "none",
        }}
      >
        <style>{`
          @keyframes input-char-bob {
            0%, 100% { transform: translateY(0); }
            50%       { transform: translateY(-5px); }
          }
        `}</style>

        {/* ── Hair ────────────────────────────────────────────────────────── */}
        {/* Main hair mass behind head */}
        <path
          d="M20 24 Q20 11 36 8 Q52 11 52 24"
          fill="currentColor"
          fillOpacity="0.14"
          stroke="currentColor"
          strokeWidth="1.3"
          strokeLinejoin="round"
        />
        {/* Two side strands falling past the ears */}
        <path d="M20 24 Q17 32 18 42" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" fill="none"/>
        <path d="M52 24 Q55 32 54 42" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" fill="none"/>
        {/* Small top cowlick */}
        <path d="M34 8 Q36 3 38 8" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" fill="none"/>

        {/* ── Head ────────────────────────────────────────────────────────── */}
        <ellipse
          cx="36" cy="24" rx="14" ry="15"
          fill="currentColor" fillOpacity="0.05"
          stroke="currentColor" strokeWidth="1.4"
        />

        {/* ── Eyes — big, expectant, looking slightly up ──────────────────── */}
        {/* Left eye */}
        <ellipse cx="29" cy="23" rx="4"   ry="4.6" stroke="currentColor" strokeWidth="1.3" fill="currentColor" fillOpacity="0.05"/>
        <ellipse cx="29" cy="21.6" rx="2.2" ry="2.5" fill="currentColor" fillOpacity="0.82"/>
        <circle  cx="27.9" cy="20.8" r="0.9"  fill="currentColor" fillOpacity="0.95"/>
        {/* Right eye */}
        <ellipse cx="43" cy="23" rx="4"   ry="4.6" stroke="currentColor" strokeWidth="1.3" fill="currentColor" fillOpacity="0.05"/>
        <ellipse cx="43" cy="21.6" rx="2.2" ry="2.5" fill="currentColor" fillOpacity="0.82"/>
        <circle  cx="41.9" cy="20.8" r="0.9"  fill="currentColor" fillOpacity="0.95"/>
        {/* Upper eyelash emphasis */}
        <path d="M25.2 18.6 Q29 17 32.8 18.6" stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>
        <path d="M39.2 18.6 Q43 17 46.8 18.6" stroke="currentColor" strokeWidth="1" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>
        {/* Eyebrows — arched up, wide-eyed wonder */}
        <path d="M24.5 16 Q29 14 33.5 15.5"   stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.6" fill="none"/>
        <path d="M38.5 15.5 Q43 14 47.5 16"   stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.6" fill="none"/>

        {/* Nose — tiny */}
        <path d="M34.5 29 Q36 30.5 37.5 29" stroke="currentColor" strokeWidth="0.9" strokeLinecap="round" strokeOpacity="0.35" fill="none"/>

        {/* Mouth — soft, closed, expectant little smile */}
        <path d="M32 33.5 Q36 36 40 33.5" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.55" fill="none"/>

        {/* ── Neck ────────────────────────────────────────────────────────── */}
        <rect x="33" y="39" width="6" height="6" rx="2" fill="currentColor" fillOpacity="0.05" stroke="currentColor" strokeWidth="0.9" strokeOpacity="0.4"/>

        {/* ── Body: sitting, slightly hunched forward (engaged posture) ────── */}
        <path
          d="M22 46 Q36 52 50 46 Q54 60 52 74 Q36 80 20 74 Q18 60 22 46Z"
          fill="currentColor" fillOpacity="0.04"
        />
        <path d="M22 46 Q18 58 18 72" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" fill="none" strokeOpacity="0.45"/>
        <path d="M50 46 Q54 58 54 72" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" fill="none" strokeOpacity="0.45"/>
        {/* Collar */}
        <path d="M28 46 Q33 44 36 46 Q39 44 44 46" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeOpacity="0.45" fill="none"/>

        {/* ── Arms: elbows on knees, hands clasped under chin ──────────────── */}
        {/* Left arm — elbow out, forearm up */}
        <path d="M22 50 Q16 58 14 66 Q12 70 16 74" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeOpacity="0.5" fill="none"/>
        {/* Right arm */}
        <path d="M50 50 Q56 58 58 66 Q60 70 56 74" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeOpacity="0.5" fill="none"/>
        {/* Forearms coming up and meeting under chin */}
        <path d="M16 74 Q22 78 28 74 Q32 70 36 68" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeOpacity="0.45" fill="none"/>
        <path d="M56 74 Q50 78 44 74 Q40 70 36 68" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeOpacity="0.45" fill="none"/>
        {/* Clasped hands just below chin — small oval */}
        <ellipse cx="36" cy="68" rx="5" ry="3.5" stroke="currentColor" strokeWidth="1.2" fill="currentColor" fillOpacity="0.05" strokeOpacity="0.5"/>
        {/* Chin resting on hands — gap between chin and hands */}
        <path d="M33 40 Q36 42 39 40" stroke="currentColor" strokeWidth="0.8" strokeLinecap="round" strokeOpacity="0.3" fill="none"/>

        {/* ── Cross-legged lap ─────────────────────────────────────────────── */}
        <path d="M20 72 Q28 76 36 74 Q44 76 52 72" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeOpacity="0.4" fill="none"/>
        {/* Left knee out */}
        <path d="M18 72 Q14 80 10 86" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeOpacity="0.38" fill="none"/>
        {/* Right knee out */}
        <path d="M54 72 Q58 80 62 86" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeOpacity="0.38" fill="none"/>

        {/* ── Musical note floating near right ear ─────────────────────────── */}
        <text
          x="52" y="20"
          fontSize="11"
          fill="currentColor"
          fillOpacity="0.38"
          fontFamily="serif"
          style={{ animation: "input-char-bob 3.6s ease-in-out 0.6s infinite" }}
        >
          ♪
        </text>
        {/* Smaller second note, higher */}
        <text
          x="58" y="13"
          fontSize="8"
          fill="currentColor"
          fillOpacity="0.22"
          fontFamily="serif"
          style={{ animation: "input-char-bob 3.6s ease-in-out 1.2s infinite" }}
        >
          ♩
        </text>
      </svg>
    </div>
  );
}
