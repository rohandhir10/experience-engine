"use client";

import { useEffect, useRef, useState } from "react";
import { useSession } from "next-auth/react";
import Link from "next/link";
import JSZip from "jszip";
import { SiteHeader } from "@/components/SiteHeader";
import { TargetLanguageSelect } from "@/components/TargetLanguageSelect";
import { Footer } from "@/components/Footer";
import { LANGUAGES } from "@/lib/languages";
import { naturalCompare } from "@/lib/naturalSort";
import {
  applyBubbleResult,
  panelToChapterBubbles,
  type ComicPanel,
} from "@/lib/comics-types";
import { guessChapterLanguage } from "@/lib/chapterLanguage";
import { AdaptRequestError, adaptChapter } from "@/lib/comicsAdapt";
import { OcrRequestError, resolvePanelSpeaker, runPanelOcr } from "@/lib/comicsOcr";
import {
  UNSAFE_REDRAW_KINDS,
  redrawPanel,
  resolveRedrawRegionText,
} from "@/lib/comicsRedraw";
import { OCR_BATCH_CONCURRENCY, runWithConcurrency } from "@/lib/concurrency";
import { ZipConversionError, zipToImageFiles } from "@/lib/zipToImages";
import { PdfConversionError, pdfToImageFiles } from "@/lib/pdfToImages";
import {
  BulkChapterMeta,
  chapterProgress,
  chapterStatusLabel,
  makeChapterMeta,
} from "@/lib/bulkChapterQueue";

// Redraw involves inpainting per panel — keep it modest to avoid hammering
// the server with concurrent inpainting requests across a whole chapter.
const REDRAW_CONCURRENCY = 2;

function fileToChapterName(file: File): string {
  return file.name.replace(/\.(zip|pdf)$/i, "");
}

function createPanel(file: File, index: number): ComicPanel {
  // Use a stable index suffix to guarantee uniqueness even when two files
  // share the same name, size, and lastModified (e.g. re-zipped placeholder
  // images or tools that reset timestamps to 0 — a real edge case that
  // produces duplicate IDs under the name+size+lastModified formula).
  return {
    id: `${file.name}-${index}`,
    fileName: file.name,
    file,
    // No preview URL — bulk mode never renders panel thumbnails, and
    // Object URLs for 40+ panels per chapter per batch add up fast.
    previewUrl: "",
    extractedText: "",
    adaptedText: "",
    why: "",
    ocrStatus: "idle",
    ocrRegions: null,
    ocrMessage: null,
    detectedLanguages: null,
    voice: null,
    regionAdaptedTexts: null,
    regionWhys: null,
    redrawRegionTexts: null,
    redrawFont: null,
    redrawRegionFonts: null,
    redrawResultUrl: null,
    redrawResultId: null,
    redrawQuality: null,
    redrawStatus: "idle",
    redrawMessage: null,
  };
}

export default function BulkComicsPage() {
  const { data: session } = useSession();
  const signedIn = Boolean(session?.castiaUserId);

  const [chapters, setChapters] = useState<BulkChapterMeta[]>([]);
  // chapterId → extracted panel images, set when the chapter is added
  const pendingFilesRef = useRef<Map<string, File[]>>(new Map());
  // chapterId → live panel state during pipeline — not React state since
  // the bulk page never renders individual panels (only counts).
  const panelsRef = useRef<Map<string, ComicPanel[]>>(new Map());

  // Blob URLs created by buildOutputZip — revoked on unmount to avoid a
  // persistent memory leak: each URL holds a Blob in browser memory and is
  // never freed otherwise (there's no browser event for "user finished
  // downloading", so we can't revoke earlier without breaking the link).
  const blobUrlsRef = useRef<string[]>([]);
  useEffect(
    () => () => {
      for (const url of blobUrlsRef.current) URL.revokeObjectURL(url);
    },
    []
  );

  const [sourceLanguage, setSourceLanguage] = useState("English");
  const [sourceLanguageTouched, setSourceLanguageTouched] = useState(false);
  const [targetLanguage, setTargetLanguage] = useState("English");
  const [seriesName, setSeriesName] = useState("");
  const [processing, setProcessing] = useState(false);
  const [conversionErrors, setConversionErrors] = useState<string[]>([]);
  const [dragActive, setDragActive] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);

  function patchChapter(id: string, patch: Partial<BulkChapterMeta>) {
    setChapters((prev) => prev.map((c) => (c.id === id ? { ...c, ...patch } : c)));
  }

  function removeChapter(id: string) {
    setChapters((prev) => prev.filter((c) => c.id !== id));
    panelsRef.current.delete(id);
    pendingFilesRef.current.delete(id);
  }

  async function addChapterFiles(files: FileList | File[]) {
    // Clear previous conversion errors — stale errors from an earlier batch
    // should not persist while the user adds a fresh set of files.
    setConversionErrors([]);
    const errors: string[] = [];
    const newMetas: BulkChapterMeta[] = [];

    for (const file of Array.from(files)) {
      const isZip =
        file.type === "application/zip" ||
        file.type === "application/x-zip-compressed" ||
        file.name.toLowerCase().endsWith(".zip");
      const isPdf =
        file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");

      if (!isZip && !isPdf) {
        errors.push(`${file.name}: only ZIP and PDF files are accepted in bulk mode`);
        continue;
      }

      let imageFiles: File[];
      try {
        imageFiles = isZip ? await zipToImageFiles(file) : await pdfToImageFiles(file);
      } catch (err) {
        const msg =
          err instanceof ZipConversionError || err instanceof PdfConversionError
            ? `${err.fileName}: ${err.message}`
            : `${file.name}: couldn't be read`;
        errors.push(msg);
        continue;
      }

      if (!imageFiles.length) {
        errors.push(`${file.name}: no panel images found`);
        continue;
      }

      imageFiles.sort((a, b) => naturalCompare(a.name, b.name));

      const name = fileToChapterName(file);
      const chapterId = `${name}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      pendingFilesRef.current.set(chapterId, imageFiles);
      newMetas.push(makeChapterMeta(chapterId, name, imageFiles.length));
    }

    if (newMetas.length) setChapters((prev) => [...prev, ...newMetas]);
    if (errors.length) setConversionErrors((prev) => [...prev, ...errors]);
  }

  async function ocrOnePanel(
    chapterId: string,
    panelId: string,
    hintLanguage: string
  ): Promise<void> {
    const panels = panelsRef.current.get(chapterId) ?? [];
    const panel = panels.find((p) => p.id === panelId);
    if (!panel) return;

    try {
      const result = await runPanelOcr(panel.file, hintLanguage);
      const updated: ComicPanel = {
        ...panel,
        ocrStatus: "done",
        ocrRegions: result.regions,
        ocrMessage: result.warning,
        detectedLanguages: result.detectedLanguages,
        extractedText: result.fullText,
        voice: resolvePanelSpeaker(result.regions) ?? null,
      };
      panelsRef.current.set(
        chapterId,
        (panelsRef.current.get(chapterId) ?? []).map((p) => (p.id === panelId ? updated : p))
      );
    } catch (err) {
      // Use the `panel` captured at function entry as the base — avoids a
      // potentially-failing .find()! re-read on a ref that may have shifted
      // while the concurrent batch was running other panels.
      const latestPanel =
        (panelsRef.current.get(chapterId) ?? []).find((p) => p.id === panelId) ?? panel;
      const errPanel: ComicPanel = {
        ...latestPanel,
        ocrStatus: "error",
        ocrMessage:
          err instanceof OcrRequestError ? err.message : "OCR failed for this panel.",
      };
      panelsRef.current.set(
        chapterId,
        (panelsRef.current.get(chapterId) ?? []).map((p) => (p.id === panelId ? errPanel : p))
      );
    }
  }

  // Returns true if the panel was redrawn, false if it was skipped or failed.
  async function redrawOnePanel(chapterId: string, panelId: string): Promise<boolean> {
    const panels = panelsRef.current.get(chapterId) ?? [];
    const panel = panels.find((p) => p.id === panelId);
    if (!panel?.ocrRegions?.length) return false;

    const regions = panel.ocrRegions
      .map((region, i) => ({
        bbox: region.bbox,
        adaptedText: resolveRedrawRegionText(panel, i).trim(),
        kind: region.kind,
      }))
      .filter((r) => r.adaptedText && !UNSAFE_REDRAW_KINDS.has(r.kind ?? ""));

    if (!regions.length) return false;

    try {
      const { dataUrl, id: redrawResultId } = await redrawPanel(panel.file, regions);
      panelsRef.current.set(
        chapterId,
        (panelsRef.current.get(chapterId) ?? []).map((p) =>
          p.id === panelId
            ? { ...p, redrawStatus: "idle", redrawResultUrl: dataUrl, redrawResultId }
            : p
        )
      );
      return true;
    } catch {
      // Panel falls back to original image in ZIP — a single redraw error
      // should not abort the whole chapter.  Callers count these failures
      // so the user knows the ZIP contains originals for those slots.
      return false;
    }
  }

  async function buildOutputZip(chapterId: string, chapterName: string): Promise<string> {
    const panels = panelsRef.current.get(chapterId) ?? [];
    const zip = new JSZip();

    // Use index-padded names rather than panel.fileName to guard against
    // the basename-collision bug: zipToImageFiles flattens folder structure
    // to basenames, so two folders each containing "001.png" would produce
    // duplicate JSZip keys and silently drop one panel (finding 1.3).
    for (let i = 0; i < panels.length; i++) {
      const panel = panels[i];
      const ext = panel.fileName.match(/\.(jpe?g|png|webp)$/i)?.[0] ?? ".png";
      const entryName = `${String(i + 1).padStart(3, "0")}${ext}`;

      if (panel.redrawResultUrl) {
        const base64 = panel.redrawResultUrl.split(",")[1];
        zip.file(entryName, base64, { base64: true });
      } else {
        zip.file(entryName, panel.file);
      }
    }

    const blob = await zip.generateAsync({
      type: "blob",
      compression: "DEFLATE",
      compressionOptions: { level: 1 },
    });
    const url = URL.createObjectURL(blob);
    blobUrlsRef.current.push(url);
    return url;
  }

  async function processOneChapter(
    chapterId: string,
    chapterName: string,
    capturedSourceLanguage: string,
    capturedSourceLanguageTouched: boolean,
    capturedTargetLanguage: string,
    capturedSeriesName: string
  ): Promise<void> {
    const files = pendingFilesRef.current.get(chapterId);
    if (!files?.length) {
      patchChapter(chapterId, {
        status: "error",
        error: "No panel images found for this chapter.",
      });
      return;
    }

    const panels = files.map((file, i) => createPanel(file, i));
    panelsRef.current.set(chapterId, panels);

    // --- OCR ---
    patchChapter(chapterId, { status: "ocr", ocrProgress: { done: 0, total: panels.length } });

    let ocrDone = 0;
    await runWithConcurrency(panels, OCR_BATCH_CONCURRENCY, async (panel) => {
      await ocrOnePanel(chapterId, panel.id, capturedSourceLanguage);
      ocrDone++;
      patchChapter(chapterId, { ocrProgress: { done: ocrDone, total: panels.length } });
    });

    // Auto-detect source language from OCR results (overrides default when
    // the user has not explicitly chosen one — same logic as the single-
    // chapter page's useEffect watching chapterLanguage).
    const currentPanels = panelsRef.current.get(chapterId) ?? [];
    const detected = guessChapterLanguage(currentPanels);
    const effectiveSourceLang =
      !capturedSourceLanguageTouched &&
      detected?.languageName &&
      (LANGUAGES as readonly string[]).includes(detected.languageName)
        ? detected.languageName
        : capturedSourceLanguage;

    // Check we have bubbles to adapt — a chapter with no detectable text
    // (pure art chapter, wrong language detection) would just spin.
    const bubbles = currentPanels.flatMap(panelToChapterBubbles);
    if (!bubbles.length) {
      // OCR built the panels array but the pipeline stops here — clean it up.
      panelsRef.current.delete(chapterId);
      patchChapter(chapterId, {
        status: "error",
        error: "No dialogue found in this chapter after OCR.",
      });
      return;
    }

    // --- Adapt ---
    patchChapter(chapterId, { status: "adapting", adaptProgress: null });

    try {
      const result = await adaptChapter(
        bubbles,
        effectiveSourceLang,
        capturedTargetLanguage,
        (progress) => {
          patchChapter(chapterId, {
            adaptProgress: {
              done: progress.completed,
              total: progress.total,
              message: progress.message,
            },
          });
          // Apply incremental per-panel results as they arrive so the ZIP
          // has the most recent text even if the job is interrupted.
          for (const panelResult of progress.panels) {
            const latest = panelsRef.current.get(chapterId) ?? [];
            panelsRef.current.set(
              chapterId,
              latest.map((p) => applyBubbleResult(p, panelResult.id, panelResult))
            );
          }
        },
        signedIn && capturedSeriesName.trim() ? capturedSeriesName.trim() : undefined
      );

      for (const panelResult of result.panels) {
        const latest = panelsRef.current.get(chapterId) ?? [];
        panelsRef.current.set(
          chapterId,
          latest.map((p) => applyBubbleResult(p, panelResult.id, panelResult))
        );
      }
    } catch (err) {
      const msg =
        err instanceof AdaptRequestError ? err.message : "Adapting this chapter failed.";
      // Adaptation failed — OCR panels are no longer needed; clean them up.
      panelsRef.current.delete(chapterId);
      patchChapter(chapterId, { status: "error", error: msg });
      return;
    }

    // --- Redraw ---
    const adaptedPanels = panelsRef.current.get(chapterId) ?? [];
    const panelsWithBubbles = adaptedPanels.filter((p) =>
      (p.ocrRegions ?? []).some(
        (region, i) =>
          resolveRedrawRegionText(p, i).trim() && !UNSAFE_REDRAW_KINDS.has(region.kind ?? "")
      )
    );

    patchChapter(chapterId, {
      status: "redrawing",
      redrawProgress: { done: 0, total: panelsWithBubbles.length },
    });

    let redrawDone = 0;
    let redrawFailed = 0;
    await runWithConcurrency(panelsWithBubbles, REDRAW_CONCURRENCY, async (panel) => {
      const succeeded = await redrawOnePanel(chapterId, panel.id);
      if (!succeeded) redrawFailed++;
      redrawDone++;
      patchChapter(chapterId, {
        redrawProgress: { done: redrawDone, total: panelsWithBubbles.length },
      });
    });

    // --- ZIP ---
    const downloadUrl = await buildOutputZip(chapterId, chapterName);
    // Clean up panel data for this chapter — files and large ComicPanel
    // objects accumulate in memory otherwise (finding 2.5).
    panelsRef.current.delete(chapterId);
    pendingFilesRef.current.delete(chapterId);

    patchChapter(chapterId, { status: "done", downloadUrl, redrawFailedCount: redrawFailed });
  }

  async function processAll() {
    if (processing) return;
    setProcessing(true);

    // Capture config at the moment "Process all" is clicked — chapters run
    // sequentially and we don't want mid-run config changes to affect later
    // chapters differently from earlier ones in the same batch.
    const capturedSource = sourceLanguage;
    const capturedSourceTouched = sourceLanguageTouched;
    const capturedTarget = targetLanguage;
    const capturedSeries = seriesName;

    const toProcess = chapters.filter(
      (c) => c.status === "pending" || c.status === "error"
    );

    for (const chapter of toProcess) {
      try {
        await processOneChapter(
          chapter.id,
          chapter.name,
          capturedSource,
          capturedSourceTouched,
          capturedTarget,
          capturedSeries
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : "Processing failed.";
        patchChapter(chapter.id, { status: "error", error: msg });
      }
    }

    setProcessing(false);
  }

  const pendingCount = chapters.filter(
    (c) => c.status === "pending" || c.status === "error"
  ).length;
  const doneCount = chapters.filter((c) => c.status === "done").length;

  return (
    <main className="min-h-screen px-6 pb-28 pt-8 sm:px-10">
      <div className="mx-auto max-w-4xl">
        <SiteHeader active="webtoons" />

        <div className="mt-10">
          <div className="flex flex-wrap items-baseline justify-between gap-3">
            <div>
              <h1 className="font-serif text-2xl text-ink dark:text-ink-dark sm:text-[1.9rem]">
                Bulk chapter processing
              </h1>
              <p className="mt-2 text-[14px] text-ink/75 dark:text-ink-dark/75">
                Each ZIP or PDF becomes one chapter — OCR, adapt, and redraw runs automatically.{" "}
                <Link
                  href="/comics"
                  className="underline decoration-ink/20 underline-offset-4 hover:text-ink/85 dark:decoration-ink-dark/20"
                >
                  Single-chapter view →
                </Link>
              </p>
            </div>
          </div>

          {/* Config row */}
          <div className="mt-6 flex flex-wrap items-center gap-3">
            <TargetLanguageSelect
              label="From"
              value={sourceLanguage}
              onChange={(next) => {
                setSourceLanguage(next);
                setSourceLanguageTouched(true);
              }}
              options={LANGUAGES.filter((l) => l !== targetLanguage)}
            />
            <TargetLanguageSelect
              label="Adapt into"
              value={targetLanguage}
              onChange={(next) => {
                setTargetLanguage(next);
                if (next === sourceLanguage) {
                  setSourceLanguage(LANGUAGES.find((l) => l !== next) ?? "English");
                }
              }}
            />
            {signedIn ? (
              <label className="inline-flex items-center gap-2 text-[13px]">
                <span className="text-ink/62 dark:text-ink-dark/62">Series</span>
                <input
                  type="text"
                  value={seriesName}
                  onChange={(e) => setSeriesName(e.target.value)}
                  placeholder="e.g. Solo Leveling (optional)"
                  className="rounded-full border border-black/[0.12] bg-white/70 px-3 py-1.5 text-[13px] text-ink placeholder:text-ink/45 outline-none transition focus:border-black/20 dark:border-white/[0.12] dark:bg-white/[0.03] dark:text-ink-dark dark:placeholder:text-ink-dark/45"
                />
              </label>
            ) : (
              <p className="text-[12px] text-ink/55 dark:text-ink-dark/55">
                <Link
                  href="/sign-in"
                  className="underline decoration-ink/20 underline-offset-4 hover:text-ink/75 dark:decoration-ink-dark/20"
                >
                  Sign in
                </Link>{" "}
                to remember character voices across chapters.
              </p>
            )}
          </div>

          {/* Drop zone — hidden once processing starts to avoid partial queue confusion */}
          {!processing && (
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragActive(false);
                void addChapterFiles(e.dataTransfer.files);
              }}
              className={`mt-6 flex flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed px-8 py-10 text-center transition ${
                dragActive
                  ? "border-accent/50 bg-accent/[0.04]"
                  : "border-accent/[0.18] bg-black/[0.015] dark:border-white/[0.15] dark:bg-white/[0.02]"
              }`}
            >
              <p className="text-[15px] font-medium text-ink dark:text-ink-dark">
                Drop chapter ZIPs or PDFs here
              </p>
              <p className="max-w-sm text-[13px] text-ink/68 dark:text-ink-dark/68">
                One ZIP or PDF per chapter. Each file is processed independently — same
                settings, sequential pipeline, one download per chapter.
              </p>
              {conversionErrors.length > 0 && (
                <div className="max-w-sm space-y-1 text-left">
                  {conversionErrors.map((err) => (
                    <p key={err} className="text-[12px] text-red-600/80 dark:text-red-400/80">
                      {err}
                    </p>
                  ))}
                </div>
              )}
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="rounded-full bg-accent px-5 py-2 text-[13px] font-medium text-white transition hover:brightness-110 active:scale-[0.97]"
              >
                Choose files
              </button>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept="application/zip,application/x-zip-compressed,.zip,application/pdf,.pdf"
                className="hidden"
                onChange={(e) => {
                  if (e.target.files) void addChapterFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>
          )}

          {/* Chapter queue */}
          {chapters.length > 0 && (
            <div className="mt-6 space-y-2">
              {chapters.map((chapter) => (
                <ChapterRow
                  key={chapter.id}
                  meta={chapter}
                  onRemove={
                    chapter.status === "pending" ||
                    chapter.status === "error" ||
                    chapter.status === "done"
                      ? () => removeChapter(chapter.id)
                      : undefined
                  }
                />
              ))}
            </div>
          )}

          {/* Action row */}
          {pendingCount > 0 && !processing && (
            <div className="mt-6 flex items-center gap-4">
              <button
                type="button"
                onClick={() => void processAll()}
                className="rounded-full bg-accent px-6 py-2.5 text-[13px] font-medium text-white transition hover:brightness-110 active:scale-[0.97]"
              >
                Process {pendingCount} chapter{pendingCount === 1 ? "" : "s"}
              </button>
              {doneCount > 0 && (
                <p className="text-[13px] text-ink/68 dark:text-ink-dark/68">
                  {doneCount} already done
                </p>
              )}
            </div>
          )}

          {processing && (
            <p className="mt-6 text-[13px] text-ink/75 dark:text-ink-dark/75">
              Processing… chapters run sequentially to preserve character voice consistency.
            </p>
          )}

          {doneCount > 0 && doneCount === chapters.length && !processing && (
            <p className="mt-6 text-[13px] text-green-600/80 dark:text-green-400/80">
              All {doneCount} chapter{doneCount === 1 ? "" : "s"} done — download each ZIP above.
            </p>
          )}
        </div>

        <div className="mt-20">
          <Footer />
        </div>
      </div>
    </main>
  );
}

function ChapterRow({ meta, onRemove }: { meta: BulkChapterMeta; onRemove?: () => void }) {
  const progress = chapterProgress(meta);
  const label = chapterStatusLabel(meta);

  const statusColor =
    meta.status === "done"
      ? "text-green-600/80 dark:text-green-400/80"
      : meta.status === "error"
        ? "text-red-500/80"
        : "text-ink/68 dark:text-ink-dark/68";

  return (
    <div className="rounded-xl border border-black/[0.09] bg-white/60 px-4 py-3 dark:border-white/[0.09] dark:bg-white/[0.03]">
      <div className="flex items-center justify-between gap-4">
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-medium text-ink dark:text-ink-dark">
            {meta.name}
          </p>
          <p className={`mt-0.5 text-[12px] ${statusColor}`}>{label}</p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {meta.status === "done" && meta.downloadUrl ? (
            <a
              href={meta.downloadUrl}
              download={`${meta.name}-castia.zip`}
              className="rounded-full bg-accent px-4 py-1.5 text-[12px] font-medium text-white transition hover:brightness-110"
            >
              Download ZIP
            </a>
          ) : meta.status === "error" ? (
            <span className="text-[12px] text-red-500/80">Failed</span>
          ) : null}
          {onRemove && (
            <button
              type="button"
              onClick={onRemove}
              aria-label="Remove chapter"
              className="rounded-full p-1 text-ink/40 transition hover:bg-black/[0.05] hover:text-ink/70 dark:text-ink-dark/40 dark:hover:bg-white/[0.06] dark:hover:text-ink-dark/70"
            >
              <svg
                width="14"
                height="14"
                viewBox="0 0 14 14"
                fill="none"
                xmlns="http://www.w3.org/2000/svg"
                aria-hidden="true"
              >
                <path
                  d="M2 2L12 12M12 2L2 12"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                />
              </svg>
            </button>
          )}
        </div>
      </div>

      {(meta.status === "ocr" ||
        meta.status === "adapting" ||
        meta.status === "redrawing") && (
        <div className="mt-2.5 h-1 w-full overflow-hidden rounded-full bg-black/[0.07] dark:bg-white/[0.07]">
          <div
            className="h-full rounded-full bg-accent transition-all duration-500"
            style={{ width: `${progress}%` }}
          />
        </div>
      )}
    </div>
  );
}
