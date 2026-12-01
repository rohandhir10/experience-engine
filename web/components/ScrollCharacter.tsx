// Manga-style reader character for the WritersRoomScroll demo.
// Drawn in pure SVG — no images, no external assets.
// The character sits in the lower-right corner and watches the
// translation process with large curious eyes, holding a glowing
// open book that shows Korean on the left page and English on the right.

export function ScrollCharacter({ opacity = 1 }: { opacity?: number }) {
  return (
    <svg
      viewBox="0 0 88 110"
      width="88"
      height="110"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden
      style={{ opacity }}
    >
      {/* ── Hair (behind head, renders first) ──────────────────────────── */}
      <path
        d="M26 22 Q25 10 44 7 Q63 10 62 22"
        fill="rgba(255,255,255,0.14)"
        stroke="rgba(255,255,255,0.60)"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
      {/* Side strands */}
      <path d="M26 22 Q22 30 23 40" stroke="rgba(255,255,255,0.45)" strokeWidth="1.4" strokeLinecap="round"/>
      <path d="M62 22 Q66 30 65 40" stroke="rgba(255,255,255,0.45)" strokeWidth="1.4" strokeLinecap="round"/>
      {/* Small top spike for personality */}
      <path d="M42 7 Q44 2 46 7" stroke="rgba(255,255,255,0.50)" strokeWidth="1.3" strokeLinecap="round" fill="none"/>

      {/* ── Head ────────────────────────────────────────────────────────── */}
      <ellipse
        cx="44" cy="22" rx="14" ry="15"
        fill="rgba(13,11,9,0.6)"
        stroke="rgba(255,255,255,0.72)"
        strokeWidth="1.5"
      />

      {/* ── Eyes (manga-large, looking upward at the content) ───────────── */}
      {/* Left eye */}
      <ellipse cx="38" cy="21" rx="3.8" ry="4.2" fill="rgba(255,255,255,0.07)" stroke="rgba(255,255,255,0.78)" strokeWidth="1.4"/>
      {/* Pupil — shifted up to sell the upward gaze */}
      <ellipse cx="38" cy="19.5" rx="2" ry="2.3" fill="rgba(255,255,255,0.88)"/>
      {/* Highlight dot */}
      <circle cx="37.1" cy="18.6" r="0.85" fill="white"/>

      {/* Right eye */}
      <ellipse cx="50" cy="21" rx="3.8" ry="4.2" fill="rgba(255,255,255,0.07)" stroke="rgba(255,255,255,0.78)" strokeWidth="1.4"/>
      <ellipse cx="50" cy="19.5" rx="2" ry="2.3" fill="rgba(255,255,255,0.88)"/>
      <circle cx="49.1" cy="18.6" r="0.85" fill="white"/>

      {/* Eyelash detail — upper lid emphasis */}
      <path d="M34.3 17.3 Q38 15.8 41.7 17.3" stroke="rgba(255,255,255,0.55)" strokeWidth="1.1" strokeLinecap="round" fill="none"/>
      <path d="M46.3 17.3 Q50 15.8 53.7 17.3" stroke="rgba(255,255,255,0.55)" strokeWidth="1.1" strokeLinecap="round" fill="none"/>

      {/* Eyebrows — arched up, slightly surprised/curious */}
      <path d="M34 14.5 Q38 12.5 42 13.8" stroke="rgba(255,255,255,0.62)" strokeWidth="1.3" strokeLinecap="round" fill="none"/>
      <path d="M46 13.8 Q50 12.5 54 14.5" stroke="rgba(255,255,255,0.62)" strokeWidth="1.3" strokeLinecap="round" fill="none"/>

      {/* Nose — tiny suggestion */}
      <path d="M43 27 Q44 28.5 45 27" stroke="rgba(255,255,255,0.35)" strokeWidth="1" strokeLinecap="round" fill="none"/>

      {/* Mouth — gentle "o" of interest/engagement */}
      <path d="M41 31 Q44 33.5 47 31" stroke="rgba(255,255,255,0.58)" strokeWidth="1.3" strokeLinecap="round" fill="none"/>

      {/* ── Neck ────────────────────────────────────────────────────────── */}
      <rect x="40.5" y="37" width="7" height="8" rx="2.5" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.38)" strokeWidth="1"/>

      {/* ── Collar / clothing top ───────────────────────────────────────── */}
      <path
        d="M28 48 Q33 43 40.5 45 Q44 47 47.5 45 Q55 43 60 48"
        stroke="rgba(255,255,255,0.48)" strokeWidth="1.5" strokeLinecap="round" fill="none"
      />

      {/* ── Body (seated, slightly forward-leaning over the book) ────────── */}
      {/* Body fill */}
      <path
        d="M28 48 Q44 54 60 48 Q66 65 64 84 Q44 90 24 84 Q22 65 28 48Z"
        fill="rgba(255,255,255,0.04)"
      />
      {/* Body outline sides */}
      <path d="M28 48 Q23 62 22 78" stroke="rgba(255,255,255,0.40)" strokeWidth="1.6" strokeLinecap="round" fill="none"/>
      <path d="M60 48 Q65 62 66 78" stroke="rgba(255,255,255,0.40)" strokeWidth="1.6" strokeLinecap="round" fill="none"/>

      {/* ── Arms ────────────────────────────────────────────────────────── */}
      {/* Left arm — reaching down to book */}
      <path d="M28 52 Q20 60 18 72 Q17 78 20 83" stroke="rgba(255,255,255,0.48)" strokeWidth="1.7" strokeLinecap="round" fill="none"/>
      {/* Right arm */}
      <path d="M60 52 Q68 60 70 72 Q71 78 68 83" stroke="rgba(255,255,255,0.48)" strokeWidth="1.7" strokeLinecap="round" fill="none"/>

      {/* ── Book ────────────────────────────────────────────────────────── */}
      {/* Soft glow behind book */}
      <ellipse cx="44" cy="92" rx="22" ry="8" fill="rgba(184,86,46,0.12)"/>

      {/* Book body — open, two pages */}
      <rect x="20" y="82" width="48" height="26" rx="2.5"
        fill="rgba(184,86,46,0.09)"
        stroke="rgba(184,86,46,0.65)"
        strokeWidth="1.5"
      />
      {/* Spine */}
      <line x1="44" y1="82" x2="44" y2="108" stroke="rgba(184,86,46,0.42)" strokeWidth="1.1"/>

      {/* Left page — Korean */}
      <line x1="22.5" y1="88" x2="42.5" y2="88" stroke="rgba(184,86,46,0.38)" strokeWidth="0.8"/>
      <line x1="22.5" y1="92" x2="41"   y2="92" stroke="rgba(184,86,46,0.28)" strokeWidth="0.8"/>
      <line x1="22.5" y1="96" x2="42.5" y2="96" stroke="rgba(184,86,46,0.38)" strokeWidth="0.8"/>
      {/* Korean glyph */}
      <text x="27" y="106" fontSize="10" fill="rgba(184,86,46,0.72)" fontFamily="serif" fontStyle="normal">나</text>

      {/* Right page — English */}
      <line x1="45.5" y1="88" x2="65.5" y2="88" stroke="rgba(184,86,46,0.32)" strokeWidth="0.8"/>
      <line x1="45.5" y1="92" x2="63.5" y2="92" stroke="rgba(184,86,46,0.24)" strokeWidth="0.8"/>
      <line x1="45.5" y1="96" x2="65.5" y2="96" stroke="rgba(184,86,46,0.32)" strokeWidth="0.8"/>
      {/* Latin letter */}
      <text x="51" y="106" fontSize="10" fill="rgba(184,86,46,0.55)" fontFamily="serif" fontStyle="italic">I</text>

      {/* ── Floating micro-glyphs drifting up from the pages ─────────────── */}
      <text x="37" y="77" fontSize="6.5" fill="rgba(184,86,46,0.30)" fontFamily="serif">는</text>
      <text x="49" y="72" fontSize="5.5" fill="rgba(184,86,46,0.20)" fontFamily="serif">그</text>
      <text x="41" y="68" fontSize="5"   fill="rgba(184,86,46,0.14)" fontFamily="serif">의</text>
    </svg>
  );
}
