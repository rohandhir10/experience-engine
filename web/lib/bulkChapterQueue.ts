export type BulkChapterStatus =
  | "pending"
  | "ocr"
  | "adapting"
  | "redrawing"
  | "done"
  | "error";

export type BulkChapterMeta = {
  id: string;
  name: string;
  totalPanels: number;
  status: BulkChapterStatus;
  ocrProgress: { done: number; total: number };
  adaptProgress: { done: number; total: number; message: string } | null;
  redrawProgress: { done: number; total: number };
  // How many panels could not be redrawn (service error, all-SFX, etc.)
  // — set when status reaches "done" so the user knows the ZIP contains
  // originals in those slots rather than redrawn panels.
  redrawFailedCount: number;
  error: string | null;
  downloadUrl: string | null;
};

export function makeChapterMeta(id: string, name: string, totalPanels: number): BulkChapterMeta {
  return {
    id,
    name,
    totalPanels,
    status: "pending",
    ocrProgress: { done: 0, total: totalPanels },
    adaptProgress: null,
    redrawProgress: { done: 0, total: totalPanels },
    redrawFailedCount: 0,
    error: null,
    downloadUrl: null,
  };
}

export function chapterStatusLabel(meta: BulkChapterMeta): string {
  switch (meta.status) {
    case "pending":
      return `${meta.totalPanels} panel${meta.totalPanels === 1 ? "" : "s"} ready`;
    case "ocr":
      return `Reading text… (${meta.ocrProgress.done}/${meta.ocrProgress.total})`;
    case "adapting":
      return meta.adaptProgress
        ? `Adapting… (${meta.adaptProgress.done}/${meta.adaptProgress.total})`
        : "Adapting chapter…";
    case "redrawing":
      return `Redrawing… (${meta.redrawProgress.done}/${meta.redrawProgress.total})`;
    case "done": {
      if (meta.redrawFailedCount > 0) {
        const attempted = meta.redrawProgress.total;
        const succeeded = attempted - meta.redrawFailedCount;
        return `Done (${succeeded}/${attempted} panels redrawn)`;
      }
      return "Done";
    }
    case "error":
      return meta.error ?? "Failed";
  }
}

/** Returns 0–100, used to fill the progress bar. */
export function chapterProgress(meta: BulkChapterMeta): number {
  switch (meta.status) {
    case "pending":
      return 0;
    case "ocr": {
      const frac = meta.ocrProgress.total > 0 ? meta.ocrProgress.done / meta.ocrProgress.total : 0;
      return frac * 35;
    }
    case "adapting": {
      if (meta.adaptProgress && meta.adaptProgress.total > 0) {
        return 35 + (meta.adaptProgress.done / meta.adaptProgress.total) * 50;
      }
      return 35;
    }
    case "redrawing": {
      const frac =
        meta.redrawProgress.total > 0 ? meta.redrawProgress.done / meta.redrawProgress.total : 0;
      return 85 + frac * 14;
    }
    case "done":
      return 100;
    case "error":
      return 0;
  }
}
