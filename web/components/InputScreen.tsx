"use client";

import { useRef, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { SiteHeader } from "./SiteHeader";
import { TargetLanguageSelect } from "./TargetLanguageSelect";
import { YoutubeImportField, type YoutubeDraft } from "./YoutubeImportField";
import { LyricsFileImportField } from "./LyricsFileImportField";
import { InputCharacter } from "./InputCharacter";
import { PipelineDiagram } from "./PipelineDiagram";
import { ScrollReveal } from "./ScrollReveal";
import { Footer } from "./Footer";
import { detectSourceLanguage } from "@/lib/detectLanguage";
import { LANGUAGES, sourceHintFor } from "@/lib/languages";
import type { YoutubeSource } from "@/lib/useAdaptSubmit";
import { FOUNDER_NAME } from "@/lib/seo";
import { musicFaqs } from "@/lib/faqs";

// Hand-bumped alongside a real content edit to this page - never
// build-time (a fresh "Updated today" on every deploy regardless of
// whether anything changed would be dishonest). Matches app/page.tsx's
// PAGE_UPDATED_DATE convention; this page has its own constant since its
// content changes on its own schedule, not the homepage's.
const PAGE_UPDATED_DATE = "2026-08-11";

const MUSIC_FAQS = musicFaqs();

const MIN_ROWS = 6;
const MAX_TEXTAREA_HEIGHT_PX = 380;

// The tool itself is identical for both personas - same pipeline, same
// languages, no gated features - so this only swaps the headline (the one
// piece of copy that's actually about *why* someone's here). The language-
// aware line below it (sourceHintFor) stays untouched for both, since it's
// real functional information, not persona framing.
type Persona = "fan" | "creator";
const PERSONA_HEADLINES: Record<Persona, [string, string]> = {
  fan: ["Adapt the feeling.", "Not just the words."],
  creator: ["Adapt your lyrics.", "Keep what makes them yours."],
};

// Mirrors engine/text_ingest.py's split_into_sections exactly - used only
// to notice when an edit has changed the section *count* a YouTube draft
// came with, so its per-section timing (positional, not content-matched)
// gets dropped rather than silently synced to the wrong lines.
function countBlocks(text: string): number {
  return text
    .trim()
    .split(/\n\s*\n+/)
    .map((b) => b.trim())
    .filter(Boolean).length;
}

export function InputScreen({
  onSubmit,
  loading,
  error,
}: {
  onSubmit: (
    text: string,
    targetLanguage: string,
    sourceLanguage?: string,
    youtube?: YoutubeSource
  ) => void;
  loading: boolean;
  error: string | null;
}) {
  const [text, setText] = useState("");
  const [targetLanguage, setTargetLanguage] = useState("English");
  // Only meaningful (and only shown) once a non-English target is picked —
  // server/main.py requires an explicit source_language for every
  // direction except "any supported language -> English", the one case
  // auto-detect has actually been tested against.
  const [sourceLanguage, setSourceLanguage] = useState("English");
  // Once the user has explicitly picked a "From" language themselves,
  // auto-detection stops overwriting it — a wrong guess should cost one
  // click, not a fight with the box every time they type.
  const [sourceLanguageTouched, setSourceLanguageTouched] = useState(false);
  const [mode, setMode] = useState<"paste" | "youtube" | "file">("paste");
  const [persona, setPersona] = useState<Persona>("fan");
  // Holds either a real YouTube draft (videoId set, syncs a video player
  // on the result page) or a .lrc/.srt draft (no video, just per-section
  // timing) - YoutubeDraft's videoId is optional for exactly this reason,
  // see that type's doc comment.
  const [timedDraft, setTimedDraft] = useState<YoutubeDraft | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  function submit() {
    if (!text.trim() || loading) return;
    const youtube: YoutubeSource | undefined = timedDraft
      ? { videoId: timedDraft.videoId, sectionTimings: timedDraft.sections }
      : undefined;
    onSubmit(
      text,
      targetLanguage,
      targetLanguage === "English" ? undefined : sourceLanguage,
      youtube
    );
  }

  function handleImported(draft: YoutubeDraft) {
    setTimedDraft(draft);
    setText(draft.draftText);
    if (!sourceLanguageTouched) {
      const detected = detectSourceLanguage(draft.draftText);
      if (detected && detected !== targetLanguage) {
        setSourceLanguage(detected);
      }
    }
    // A textarea that wasn't yet mounted/measured can't auto-grow from a
    // ref call made before React commits the new value - next tick is
    // enough for that paint to have happened.
    setTimeout(() => {
      if (textareaRef.current) autoGrow(textareaRef.current);
    }, 0);
  }

  function autoGrow(el: HTMLTextAreaElement) {
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, MAX_TEXTAREA_HEIGHT_PX)}px`;
  }

  return (
    <main className="min-h-screen bg-paper px-6 pb-28 pt-8 dark:bg-paper-dark sm:px-10">
      {/* Was a permanently-dark shell regardless of the site's own theme
          toggle - real feedback was that /music (along with the homepage)
          silently had no light mode at all, unlike every other page on the
          site. Theme-reactive now, same as /comics and /how-it-works.
          Sign In / Get Started live in the nav, same as every page, but
          there's no pricing table or feature grid competing with the
          input itself. Fixed top margin below, not flex-1-centered — same
          convention as every other page (dashboard/pricing/sign-in all
          use a fixed mt-*), so the gap before the showcase card stays
          consistent instead of stretching or shrinking with viewport
          height. */}
      <SiteHeader active="webtoons" />

      {/* Two columns from lg up: the real proof (a real captured result,
          see the image below) sits beside the headline instead of only
          appearing further down the page - "show, don't just tell,
          immediately" without inventing a capability to show. Below lg,
          this collapses to the original single centered column with the
          image stacked underneath, same content either way. */}
      <div className="mx-auto grid w-full max-w-5xl gap-12 pt-16 sm:pt-20 lg:grid-cols-[1.05fr_0.95fr] lg:items-center lg:gap-10">
      <div
        data-screenshot="hero"
        className="mx-auto flex w-full max-w-2xl flex-col items-center text-center lg:mx-0 lg:items-start lg:text-left"
      >
        {/* Same tool, same pipeline, no gated features either side - this
            only swaps the headline to speak to why someone's actually
            here, since a fan adapting a favorite song and a songwriter
            adapting their own lyrics want to hear a different promise
            first even though what happens next is identical. */}
        <div className="animate-fade-up flex items-center gap-1 rounded-full border border-black/10 p-1 text-[12px] dark:border-white/10">
          <button
            type="button"
            onClick={() => setPersona("fan")}
            aria-pressed={persona === "fan"}
            className={`rounded-full px-3.5 py-1.5 transition ${
              persona === "fan"
                ? "bg-ink text-paper dark:bg-white dark:text-black"
                : "text-ink/75 hover:text-ink/80 dark:text-white/75 dark:hover:text-white/80"
            }`}
          >
            Adapting a song I love
          </button>
          <button
            type="button"
            onClick={() => setPersona("creator")}
            aria-pressed={persona === "creator"}
            className={`rounded-full px-3.5 py-1.5 transition ${
              persona === "creator"
                ? "bg-ink text-paper dark:bg-white dark:text-black"
                : "text-ink/75 hover:text-ink/80 dark:text-white/75 dark:hover:text-white/80"
            }`}
          >
            Adapting my own lyrics
          </button>
        </div>

        {/* font-serif, not font-semibold sans - this was the one h1 on
            the whole site rendering in the plain sans fallback while
            every other page's h1 (home, comics, pricing, about, sign-in,
            the whole content library) uses the serif editorial voice.
            Real inconsistency on the flagship product page, not a
            deliberate choice - nothing here ever argued for treating
            this headline differently. */}
        <h1 className="animate-fade-up mt-5 font-serif text-[2.3rem] leading-[1.1] tracking-tight text-ink dark:text-white sm:text-[2.9rem]">
          {PERSONA_HEADLINES[persona][0]}
          <br />
          {PERSONA_HEADLINES[persona][1]}
        </h1>
        <p
          className="animate-fade-up mt-4 text-[14px] text-ink/78 dark:text-white/62"
          style={{ animationDelay: "80ms" }}
        >
          {sourceHintFor(targetLanguage, sourceLanguage)}
        </p>
        {/* A real byline (linking to the one page with a real Person
            bio) plus a real, hand-bumped edit date - kept to one small,
            low-opacity line so it doesn't compete with the actual
            interactive controls just below it. No photo: none exists,
            and a stock/generated one would be a fabricated credential
            this codebase's no-fabrication discipline rules out. */}
        <p
          className="animate-fade-up mt-2 text-[11.5px] text-ink/68 dark:text-white/58"
          style={{ animationDelay: "90ms" }}
        >
          Built by{" "}
          <Link href="/about" className="underline decoration-ink/15 underline-offset-4 hover:text-ink/78 dark:decoration-white/15 dark:hover:text-white/68">
            {FOUNDER_NAME}
          </Link>
          {" · "}Updated{" "}
          <time dateTime={PAGE_UPDATED_DATE}>
            {new Date(PAGE_UPDATED_DATE + "T00:00:00Z").toLocaleDateString("en-US", {
              month: "long",
              day: "numeric",
              year: "numeric",
              timeZone: "UTC",
            })}
          </time>
        </p>

        <div
          className="animate-fade-up mt-5 flex flex-col items-center gap-4 lg:items-start"
          style={{ animationDelay: "120ms" }}
        >
          <div className="flex flex-wrap items-center justify-center gap-3 lg:justify-start">
            {targetLanguage !== "English" && (
              <TargetLanguageSelect
                label="From"
                value={sourceLanguage}
                onChange={(next) => {
                  setSourceLanguage(next);
                  setSourceLanguageTouched(true);
                }}
                options={LANGUAGES.filter((lang) => lang !== targetLanguage)}
              />
            )}
            <TargetLanguageSelect
              label="Adapt into"
              value={targetLanguage}
              onChange={(next) => {
                setTargetLanguage(next);
                if (next === sourceLanguage) {
                  // Source and target can't match - fall back to
                  // whichever of the roster isn't the new target.
                  setSourceLanguage(LANGUAGES.find((lang) => lang !== next) ?? "English");
                }
              }}
            />
          </div>

          <div className="flex items-center gap-1 rounded-full border border-black/10 p-1 text-[13px] dark:border-white/10">
            <button
              type="button"
              onClick={() => setMode("paste")}
              className={`rounded-full px-4 py-1.5 transition ${
                mode === "paste"
                  ? "bg-ink text-paper dark:bg-white dark:text-black"
                  : "text-ink/68 hover:text-ink/80 dark:text-white/68 dark:hover:text-white/80"
              }`}
            >
              Paste lyrics
            </button>
            <button
              type="button"
              onClick={() => setMode("youtube")}
              className={`rounded-full px-4 py-1.5 transition ${
                mode === "youtube"
                  ? "bg-ink text-paper dark:bg-white dark:text-black"
                  : "text-ink/68 hover:text-ink/80 dark:text-white/68 dark:hover:text-white/80"
              }`}
            >
              From YouTube
            </button>
            <button
              type="button"
              onClick={() => setMode("file")}
              className={`rounded-full px-4 py-1.5 transition ${
                mode === "file"
                  ? "bg-ink text-paper dark:bg-white dark:text-black"
                  : "text-ink/68 hover:text-ink/80 dark:text-white/68 dark:hover:text-white/80"
              }`}
            >
              Import .lrc/.srt
            </button>
          </div>

          {mode === "youtube" && (
            <div className="w-full max-w-md">
              <YoutubeImportField onImported={handleImported} />
              {timedDraft && (
                <p className="mt-3 text-[12px] leading-relaxed text-ink/75 dark:text-white/68">
                  {timedDraft.warning} Review the text below before adapting it.
                </p>
              )}
            </div>
          )}

          {mode === "file" && (
            <div className="w-full max-w-md">
              <LyricsFileImportField onImported={handleImported} />
              {timedDraft && (
                <p className="mt-3 text-[12px] leading-relaxed text-ink/75 dark:text-white/68">
                  {timedDraft.warning} Review the text below before adapting it.
                </p>
              )}
            </div>
          )}
        </div>

        <form
          className="animate-fade-up mt-9 w-full"
          style={{ animationDelay: "160ms" }}
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <label htmlFor="lyrics" className="sr-only">
            Paste song lyrics
          </label>
          {/* Relative wrapper so the idle character can sit in the corner */}
          <div className="relative">
            <textarea
              ref={textareaRef}
              id="lyrics"
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                autoGrow(e.target);
                if (timedDraft && countBlocks(e.target.value) !== timedDraft.sections.length) {
                  // The edit changed how many sections this splits into -
                  // the draft's positional timing no longer means anything,
                  // so drop it rather than sync to the wrong lyric line.
                  setTimedDraft(null);
                }
                if (!sourceLanguageTouched) {
                  const detected = detectSourceLanguage(e.target.value);
                  if (detected && detected !== targetLanguage) {
                    setSourceLanguage(detected);
                  }
                }
              }}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                  e.preventDefault();
                  submit();
                }
              }}
              placeholder="Paste song lyrics…"
              rows={MIN_ROWS}
              autoFocus
              aria-describedby={error ? "lyrics-error" : undefined}
              className="w-full resize-none overflow-y-auto rounded-2xl border border-black/10 bg-black/[0.02] px-6 py-5 text-[15px] leading-relaxed text-ink placeholder:text-ink/45 transition focus:border-black/20 dark:border-white/10 dark:bg-white/[0.04] dark:text-white dark:placeholder:text-white/38 dark:focus:border-white/20"
            />
            {/* Idle character — fades out the moment the user starts typing */}
            <div className="absolute bottom-3 right-4">
              <InputCharacter visible={!text.trim()} />
            </div>
          </div>

          {error && (
            <p id="lyrics-error" role="alert" className="mt-3 text-[13px] text-red-500/80 dark:text-red-400/80">
              {error}
            </p>
          )}

          <div className="mt-6 flex items-center justify-center gap-4 lg:justify-start">
            <button
              type="submit"
              disabled={!text.trim() || loading}
              className="inline-flex items-center justify-center gap-2 rounded-full bg-ink px-8 py-3 text-[14px] font-medium text-paper transition active:scale-[0.97] disabled:cursor-not-allowed disabled:opacity-30 dark:bg-white dark:text-black"
            >
              {loading && (
                <span className="h-3 w-3 animate-spin rounded-full border-[1.5px] border-paper/30 border-t-paper dark:border-black/30 dark:border-t-black" />
              )}
              {loading ? "Listening" : "Adapt Song"}
            </button>

            {text.trim() && !loading && (
              <span className="animate-fade-up text-[12px] text-ink/75 dark:text-white/70">⌘ + Enter</span>
            )}
          </div>
        </form>

        {/* "See how it works," not "see an example" - the one real demo
            available (lib/demo-data.ts) is a specific romantic Bollywood
            ballad, since it's the only fully-captured production run in
            the project. Framing it as THE example implies that's the
            kind of song this is for; framing it as a mechanism demo
            (literal vs. adapted vs. why, for one song, in one language)
            is honest regardless of which song happens to illustrate it -
            see the banner on the demo page itself for the same reasoning. */}
        <Link
          href="/comics"
          className="animate-fade-up mt-8 text-[13px] text-ink/75 underline decoration-ink/15 underline-offset-4 transition hover:text-ink/78 hover:decoration-ink/30 dark:text-white/68 dark:decoration-white/15 dark:hover:text-white/72 dark:hover:decoration-white/30"
          style={{ animationDelay: "220ms" }}
        >
          See how it works
        </Link>
      </div>

      {/* The real proof, brought up from further down the page instead
          of only appearing after several scrolls (this exact image also
          used to be the first "How it works" card - it now lives here
          instead of there, not duplicated in both places). Still a real
          captured screenshot, not a mockup - see MockWindow.tsx's own
          doc comment for why this project won't fabricate one. A soft
          neutral glow (not colored - AmbientGlow.tsx's own rule reserves
          the accent color for interactive states, never background
          decoration) sits behind it so it reads as the page's visual
          anchor rather than a flat inline image. */}
      <div
        className="animate-fade-up relative mx-auto w-full max-w-md lg:mx-0 lg:max-w-none"
        style={{ animationDelay: "160ms" }}
      >
        <div
          aria-hidden
          className="absolute -inset-8 -z-10 rounded-full bg-black/[0.04] blur-3xl dark:bg-white/[0.06]"
        />
        <Image
          src="/screenshots/comparison-card.png"
          alt="A real CASTIA result: the literal reading next to the adapted line, with a plain-language reason for the change"
          width={672}
          height={637}
          priority
          className="w-full rounded-2xl border border-black/10 shadow-[0_20px_60px_-15px_rgba(0,0,0,0.12)] dark:border-white/10 dark:shadow-[0_20px_60px_-15px_rgba(0,0,0,0.6)]"
        />
      </div>
      </div>

      {/* A language matrix, not a single lyric — CASTIA supports six
          languages in any direction, and the only real, fully-benchmarked
          comparison example ever generated (see benchmark/README.md)
          happens to be one Hindi/Punjabi song. Showing that one example
          prominently and unprompted on the homepage read as "built for
          Hindi songs," which is the opposite of what this tool is. This
          states the actual language coverage instead of implying it from
          a single sample - no /compare page to link to anymore (see
          the Use Cases section below for why). */}
      <div
        data-screenshot="language-chips"
        className="animate-fade-up mx-auto mt-16 w-full max-w-2xl text-center"
        style={{ animationDelay: "260ms" }}
      >
        <p className="text-[12px] uppercase tracking-[0.15em] text-ink/75 dark:text-white/70">
          Six languages, any direction
        </p>
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
          {LANGUAGES.map((lang) => (
            <span
              key={lang}
              className="rounded-full border border-black/10 px-3 py-1 text-[13px] text-ink/72 dark:border-white/10 dark:text-white/68"
            >
              {lang}
            </span>
          ))}
        </div>
      </div>

      {/* "How it works," replacing the old /compare page entirely. That
          page's only content was one real Hindi song shown against Google
          Translate/a single GPT prompt — informative, but it was also the
          site's one piece of "proof," and pairing a features section with
          it would have re-created the exact single-example problem this
          whole pass exists to fix (one language standing in for the whole
          product). Each card below shows either a real screenshot of the
          actual product (comparison-card.png, dashboard-workspace.png —
          see scripts/capture-screenshots.mjs) or, for the YouTube import
          step, real words describing a real review step — no macOS-style
          window chrome, no abstract grey placeholder bars standing in for
          "processing." The real benchmark tooling (benchmark/cli.py) still
          exists for internal quality checks; it just isn't a public page
          anymore. */}
      <div
        id="features"
        className="animate-fade-up mx-auto mt-24 w-full max-w-4xl scroll-mt-20"
        style={{ animationDelay: "280ms" }}
      >
        <p className="text-[12px] uppercase tracking-[0.15em] text-ink/75 dark:text-white/70">How it works</p>
        <h2 className="mt-3 max-w-lg font-serif text-[1.7rem] leading-[1.25] text-ink dark:text-white sm:text-[2rem]">
          Not translation.
          <br />A rewrite that still means it.
        </h2>

        <div className="mt-8 grid grid-cols-1 items-start gap-5 sm:grid-cols-2">
          <FeatureCard
            title="Imports straight from YouTube"
            description="Paste a link and the captions come back as reviewable sections — read them over, fix anything, then adapt. Nothing goes out the door unread."
          >
            <div className="flex h-full flex-col justify-center gap-3 rounded-lg border border-black/[0.10] bg-black/[0.015] p-5 dark:border-white/10 dark:bg-white/[0.03]">
              <div className="flex items-center gap-2 rounded-lg border border-black/[0.10] bg-black/[0.015] px-3 py-2 dark:border-white/10 dark:bg-white/[0.03]">
                <svg viewBox="0 0 24 24" className="h-3.5 w-3.5 shrink-0 fill-ink/30 dark:fill-white/30">
                  <path d="M8 5.5v13l11-6.5z" />
                </svg>
                <span className="truncate text-[11px] text-ink/75 dark:text-white/68">youtube.com/watch?v=…</span>
              </div>
              <p className="text-[12px] leading-relaxed text-ink/68 dark:text-white/62">
                Captions land as a draft you read and edit first — a starting point, not a
                finished adaptation.
              </p>
            </div>
          </FeatureCard>

          <FeatureCard
            title="Keep what you find"
            description="Star a result or file it into a collection from the dashboard — it's there next time, tied to your account, not lost in a chat history."
          >
            <Image
              src="/screenshots/dashboard-workspace.png"
              alt="The CASTIA dashboard: language pickers and lyric box alongside the sidebar for saved collections"
              width={900}
              height={420}
              className="w-full rounded-lg border border-black/10 dark:border-white/10"
            />
          </FeatureCard>
        </div>
      </div>

      {/* An honest architecture diagram, not a screenshot - the actual
          Writers' Room pipeline (docs/WRITERS_ROOM_V1.md), server-side
          and with no UI surface to screenshot in the first place. Real
          scroll-triggered reveal (ScrollReveal, not the page-load-only
          .animate-fade-up the sections above use) since this sits well
          below the fold. */}
      <ScrollReveal className="mx-auto mt-24 w-full max-w-4xl">
        <p className="text-[12px] uppercase tracking-[0.15em] text-ink/75 dark:text-white/70">
          Under the hood
        </p>
        <h2 className="mt-3 max-w-lg font-serif text-[1.7rem] leading-[1.25] text-ink dark:text-white sm:text-[2rem]">
          A real Writers' Room, not one prompt.
        </h2>
        <p className="mt-3 max-w-xl text-[13px] leading-relaxed text-ink/68 dark:text-white/62">
          Every line goes through the same pipeline: a literal translation to
          anchor against, five differently-angled creative rewrites, then a
          Judge that rules against the anchor and logs every real departure
          with a reason — the same "why" note shown above.
        </p>
        <div className="mt-8">
          <PipelineDiagram />
        </div>
      </ScrollReveal>

      <ScrollReveal className="mx-auto mt-24 w-full max-w-2xl">
        <h2 className="text-center font-serif text-[1.6rem] leading-[1.25] text-ink dark:text-white sm:text-[1.9rem]">
          Common questions
        </h2>
        <div className="mt-8 space-y-6">
          {MUSIC_FAQS.map((faq) => (
            <div key={faq.question} className="border-b border-black/[0.10] pb-6 dark:border-white/[0.10]">
              <h3 className="font-serif text-[15px] text-ink dark:text-white">{faq.question}</h3>
              <p className="mt-2 text-[13px] leading-relaxed text-ink/78 dark:text-white/75">{faq.answer}</p>
            </div>
          ))}
        </div>
        <p className="mt-6 text-center text-[13px] text-ink/68 dark:text-white/62">
          <Link href="/faq" className="underline decoration-ink/20 underline-offset-4 hover:text-ink/78 dark:decoration-white/20 dark:hover:text-white/78">
            See all FAQs
          </Link>
          {" · "}
          <Link href="/pricing" className="underline decoration-ink/20 underline-offset-4 hover:text-ink/78 dark:decoration-white/20 dark:hover:text-white/78">
            See pricing
          </Link>
        </p>
      </ScrollReveal>

      <Footer />
    </main>
  );
}

function FeatureCard({
  span,
  title,
  description,
  children,
}: {
  span?: string;
  title: string;
  description: string;
  children: React.ReactNode;
}) {
  return (
    <div className={`${span ?? ""} flex flex-col`}>
      <div className="flex-1 overflow-hidden rounded-xl border border-black/[0.12] bg-black/[0.01] p-3 dark:border-white/10 dark:bg-white/[0.02]">
        {children}
      </div>
      <h3 className="mt-4 text-[14px] font-medium text-ink/85 dark:text-white/85">{title}</h3>
      <p className="mt-1.5 text-[13px] leading-relaxed text-ink/68 dark:text-white/62">{description}</p>
    </div>
  );
}
