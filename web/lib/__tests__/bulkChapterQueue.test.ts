import { describe, it, expect } from "vitest";
import {
  makeChapterMeta,
  chapterStatusLabel,
  chapterProgress,
  type BulkChapterMeta,
} from "../bulkChapterQueue";

function meta(overrides: Partial<BulkChapterMeta> = {}): BulkChapterMeta {
  return { ...makeChapterMeta("ch1", "Chapter 1", 10), ...overrides };
}

describe("makeChapterMeta", () => {
  it("creates pending meta with zero progress", () => {
    const m = makeChapterMeta("id", "Name", 5);
    expect(m.id).toBe("id");
    expect(m.name).toBe("Name");
    expect(m.totalPanels).toBe(5);
    expect(m.status).toBe("pending");
    expect(m.ocrProgress).toEqual({ done: 0, total: 5 });
    expect(m.adaptProgress).toBeNull();
    expect(m.redrawProgress).toEqual({ done: 0, total: 5 });
    expect(m.redrawFailedCount).toBe(0);
    expect(m.error).toBeNull();
    expect(m.downloadUrl).toBeNull();
  });
});

describe("chapterStatusLabel", () => {
  it("pending: shows panel count", () => {
    expect(chapterStatusLabel(meta({ status: "pending" }))).toBe("10 panels ready");
  });

  it("pending: singular for 1 panel", () => {
    expect(chapterStatusLabel(makeChapterMeta("x", "x", 1))).toBe("1 panel ready");
  });

  it("ocr: shows done/total", () => {
    expect(
      chapterStatusLabel(meta({ status: "ocr", ocrProgress: { done: 3, total: 10 } }))
    ).toBe("Reading text… (3/10)");
  });

  it("adapting: without adaptProgress", () => {
    expect(chapterStatusLabel(meta({ status: "adapting", adaptProgress: null }))).toBe(
      "Adapting chapter…"
    );
  });

  it("adapting: with adaptProgress", () => {
    expect(
      chapterStatusLabel(
        meta({
          status: "adapting",
          adaptProgress: { done: 4, total: 10, message: "" },
        })
      )
    ).toBe("Adapting… (4/10)");
  });

  it("redrawing: shows done/total", () => {
    expect(
      chapterStatusLabel(
        meta({ status: "redrawing", redrawProgress: { done: 7, total: 10 } })
      )
    ).toBe("Redrawing… (7/10)");
  });

  it("done: no failures shows Done", () => {
    expect(
      chapterStatusLabel(
        meta({
          status: "done",
          redrawProgress: { done: 10, total: 10 },
          redrawFailedCount: 0,
        })
      )
    ).toBe("Done");
  });

  it("done: with failures shows succeeded/attempted", () => {
    expect(
      chapterStatusLabel(
        meta({
          status: "done",
          redrawProgress: { done: 10, total: 10 },
          redrawFailedCount: 3,
        })
      )
    ).toBe("Done (7/10 panels redrawn)");
  });

  it("error: uses error string", () => {
    expect(chapterStatusLabel(meta({ status: "error", error: "OCR failed" }))).toBe(
      "OCR failed"
    );
  });

  it("error: falls back to Failed when error is null", () => {
    expect(chapterStatusLabel(meta({ status: "error", error: null }))).toBe("Failed");
  });
});

describe("chapterProgress", () => {
  it("pending → 0", () => {
    expect(chapterProgress(meta({ status: "pending" }))).toBe(0);
  });

  it("ocr 0/10 → 0", () => {
    expect(chapterProgress(meta({ status: "ocr", ocrProgress: { done: 0, total: 10 } }))).toBe(0);
  });

  it("ocr 5/10 → 17.5 (half of 35)", () => {
    expect(chapterProgress(meta({ status: "ocr", ocrProgress: { done: 5, total: 10 } }))).toBe(
      17.5
    );
  });

  it("ocr 10/10 → 35", () => {
    expect(chapterProgress(meta({ status: "ocr", ocrProgress: { done: 10, total: 10 } }))).toBe(35);
  });

  it("ocr with zero total → 0 (no divide-by-zero)", () => {
    expect(chapterProgress(meta({ status: "ocr", ocrProgress: { done: 0, total: 0 } }))).toBe(0);
  });

  it("adapting without adaptProgress → 35", () => {
    expect(chapterProgress(meta({ status: "adapting", adaptProgress: null }))).toBe(35);
  });

  it("adapting 0/10 → 35", () => {
    expect(
      chapterProgress(
        meta({ status: "adapting", adaptProgress: { done: 0, total: 10, message: "" } })
      )
    ).toBe(35);
  });

  it("adapting 5/10 → 60 (35 + 25)", () => {
    expect(
      chapterProgress(
        meta({ status: "adapting", adaptProgress: { done: 5, total: 10, message: "" } })
      )
    ).toBe(60);
  });

  it("adapting 10/10 → 85", () => {
    expect(
      chapterProgress(
        meta({ status: "adapting", adaptProgress: { done: 10, total: 10, message: "" } })
      )
    ).toBe(85);
  });

  it("adapting with zero total → 35 (no divide-by-zero)", () => {
    expect(
      chapterProgress(
        meta({ status: "adapting", adaptProgress: { done: 0, total: 0, message: "" } })
      )
    ).toBe(35);
  });

  it("redrawing 0/10 → 85", () => {
    expect(
      chapterProgress(meta({ status: "redrawing", redrawProgress: { done: 0, total: 10 } }))
    ).toBe(85);
  });

  it("redrawing 7/10 → 94.8 (85 + 9.8)", () => {
    expect(
      chapterProgress(meta({ status: "redrawing", redrawProgress: { done: 7, total: 10 } }))
    ).toBeCloseTo(85 + 9.8, 5);
  });

  it("redrawing 10/10 → 99", () => {
    expect(
      chapterProgress(meta({ status: "redrawing", redrawProgress: { done: 10, total: 10 } }))
    ).toBe(99);
  });

  it("redrawing with zero total → 85 (no divide-by-zero)", () => {
    expect(
      chapterProgress(meta({ status: "redrawing", redrawProgress: { done: 0, total: 0 } }))
    ).toBe(85);
  });

  it("done → 100", () => {
    expect(chapterProgress(meta({ status: "done" }))).toBe(100);
  });

  it("error → 0", () => {
    expect(chapterProgress(meta({ status: "error" }))).toBe(0);
  });
});
