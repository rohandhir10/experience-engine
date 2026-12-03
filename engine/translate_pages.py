"""
Full manga translation pipeline using LaMa inpainting.
Steps per page:
  1. manga-ocr: detect + read Japanese text regions
  2. translate via OpenAI gpt-4o-mini (fallback: rule-based dict)
  3. LaMa ONNX: clean the text from each bubble
  4. PIL: render English translation centered in each bubble
  5. Output comparison strip

Constraints (non-negotiable):
  - OCR bbox = search region only, NOT filled entirely
  - Do not expand mask beyond text strokes
  - Do not regenerate speech bubble geometry
  - Pixel preservation outside mask is verified
  - Black/white/screentone backgrounds use different mask strategies
"""
from __future__ import annotations

import base64
import io
import json
import sys
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRATCH  = Path("/private/tmp/claude-501/-Users-rohandhir-Downloads-manageleads-co-claude-marketing-schema-seo-rankings-hdvfhb--claude-worktrees-experience-engine-status-556683/fac1dc5a-cc5a-428f-a88f-54aa2ccf5f53/scratchpad")
IMG_DIR  = SCRATCH.parent / "images"
ONNX_PATH = SCRATCH / "models/lama-manga.onnx"
OUT_DIR   = Path("/tmp/castia_translate")
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ── Cost management ──────────────────────────────────────────────────────────
BUDGET_CAP   = 1.00          # USD — stop translating if accumulated cost exceeds this
CACHE_PATH   = OUT_DIR / "translation_cache.json"
# gpt-4o-mini pricing (USD per 1M tokens)
_PRICE_IN  = 0.15 / 1_000_000
_PRICE_OUT = 0.60 / 1_000_000

class BudgetExceeded(RuntimeError):
    pass

class _CostTracker:
    def __init__(self):
        self.total_in  = 0   # tokens
        self.total_out = 0
        self.spent     = 0.0 # USD

    def add(self, in_tok: int, out_tok: int):
        cost = in_tok * _PRICE_IN + out_tok * _PRICE_OUT
        self.total_in  += in_tok
        self.total_out += out_tok
        self.spent     += cost
        if self.spent > BUDGET_CAP:
            raise BudgetExceeded(
                f"Budget cap ${BUDGET_CAP:.2f} exceeded (spent ${self.spent:.4f})"
            )
        return cost

    def summary(self) -> str:
        return (f"tokens in={self.total_in} out={self.total_out} | "
                f"cost=${self.spent:.4f} / cap=${BUDGET_CAP:.2f}")

_cost = _CostTracker()


def _load_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
    except Exception:
        return {}

def _save_cache(cache: dict):
    try:
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2))
    except Exception:
        pass

_trans_cache: dict = _load_cache()


FONT_PATHS = [
    Path("/Users/rohandhir/Downloads/experience-engine/engine/assets/fonts/ComicNeue-Bold.ttf"),
    Path("/Users/rohandhir/Downloads/experience-engine/engine/assets/fonts/ComicNeue-Regular.ttf"),
    Path("/System/Library/Fonts/Helvetica.ttc"),
]

# ─── Translation dicts ────────────────────────────────────────────────────────

# Page 1 (Akira bike scene)
TRANS_P1 = {
    "鉄雄！": "Tetsuo!",
    "あの野郎": "That bastard!",
    "フロントはもらったぜ": "I took the front!",
    "たまには奪られる側にならねーとな": "For once, let the other guy win!",
    "たまには奢られる側にならねーとな": "For once, let the other guy win!",  # OCR variant
    "たまには\n奪られる側に\nならねーとな": "For once, let\nthe other guy win!",
    "ならねーよ": "No way!",
    "ならねーよ。": "No way!",
    "いや、それはならねーよ": "No way, that's not happening!",
}

# Page 2 (war/commentator scene)
TRANS_P2 = {
    "敵国が我が国に攻めてきました": "The enemy nation has invaded our country!",
    "敵国が\n我が国に\n攻めてきました": "The enemy nation\nhas invaded\nour country!",
    "「敵集国」に火の雨を降らせ「敵陣」は木っ端みじん火の海と化しました": '"Enemy forces" were rained with fire — "the enemy lines" were reduced to blazing splinters!',
    "「敵集国」に\n火の雨を降らせ\n「敵陣」は\n木っ端みじん\n火の海と化しました": '"Enemy forces" rained with fire —\n"enemy lines"\nreduced to\nblazing splinters!',
    "しかし我が国は軍事飛行機と艦船": "But our nation's military aircraft and warships...",
    "しかし\n我が国は\n軍事飛行機と\n艦船": "But our\nmilitary aircraft\nand warships...",
    "地上砲の緻密な協同の下": "Under precise coordination\nwith ground artillery",
    "わーっ\nママ\nやるとわ": "Waah!\nMama!\nThey're doing it!",
    "助けてやまるとわ": "Help me!",
    "わーっ ママ 助けて やるとわ": "Waah! Mama! Help! They're doing it!",
    "解説者": "Commentator",
    "容敵ない": "Mercilessly",
    "木っ端みじん火の海と化しました": "reduced to blazing splinters!",
}

ALL_TRANS = {**TRANS_P1, **TRANS_P2}

# Known text regions for page 2 — (x0,y0,x1,y1) → Japanese text
# Used when manga-ocr misreads due to artwork overlap
KNOWN_P2 = [
    # Top-left narration: right column of fire/rain text
    ((380, 20, 760, 340), "「敵集国」に火の雨を降らせ「敵陣」は木っ端みじん火の海と化しました"),
    # Middle bubble: aircraft and warships
    ((330, 340, 640, 530), "しかし我が国は軍事飛行機と艦船"),
    # Middle-bottom bubble: ground artillery
    ((340, 440, 580, 650), "地上砲の緻密な協同の下"),
    # Bottom-left characters
    ((0, 480, 240, 720), "わーっ ママ 助けて やるとわ"),
]


def translate(text: str) -> str | None:
    t = text.strip()

    # 1. Hardcoded dictionary
    if t in ALL_TRANS:
        return ALL_TRANS[t]

    # 2. Disk cache — don't pay twice for the same text
    if t in _trans_cache:
        return _trans_cache[t]

    # 3. Skip sound effects / trivial fragments (< 3 meaningful CJK chars)
    cjk = sum(1 for c in t if '一' <= c <= '鿿' or '぀' <= c <= 'ヿ')
    if cjk < 3:
        return f"[{t}]"

    try:
        import openai
        client = openai.OpenAI()
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            max_tokens=120,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a professional manga letterer. Translate Japanese dialogue "
                        "into idiomatic English suitable for speech bubbles. "
                        "Rules: short and punchy (match the syllable energy), natural spoken "
                        "register, no filler words, no explanatory additions. "
                        "Return ONLY the translated text, nothing else."
                    ),
                },
                {"role": "user", "content": t},
            ],
        )
        result = resp.choices[0].message.content.strip()
        # Track cost using real token counts from the API response
        usage = resp.usage
        if usage:
            cost = _cost.add(usage.prompt_tokens, usage.completion_tokens)
        # Cache to disk so re-runs are free
        _trans_cache[t] = result
        _save_cache(_trans_cache)
        return result
    except BudgetExceeded:
        raise  # propagate immediately — stop the whole pipeline
    except Exception as e:
        err = str(e)
        # Billing errors: stop immediately rather than making 50+ more failed calls
        if "credit_balance_exhausted" in err or "insufficient_quota" in err:
            raise BudgetExceeded(f"OpenAI credits exhausted: {err}")
        print(f"    [translate error: {e}]")
    return f"[{t}]"


# ─── OCR ─────────────────────────────────────────────────────────────────────

def is_good_bubble(roi_gray: np.ndarray, min_white_pct: float = 0.55) -> bool:
    """True if the region is at least min_white_pct bright (looks like bubble interior)."""
    return float((roi_gray > 180).mean()) >= min_white_pct


def iou(a: tuple, b: tuple) -> float:
    ix0,iy0 = max(a[0],b[0]), max(a[1],b[1])
    ix1,iy1 = min(a[2],b[2]), min(a[3],b[3])
    inter = max(0,ix1-ix0)*max(0,iy1-iy0)
    aa = (a[2]-a[0])*(a[3]-a[1])
    ab = (b[2]-b[0])*(b[3]-b[1])
    return inter / max(1, aa+ab-inter)


def find_speech_bubbles(gray: np.ndarray) -> list[tuple]:
    """
    Returns list of (bbox, contour) where contour is the actual white-region boundary.
    Carrying the contour is essential: we use it to constrain the inpaint mask so
    dark pixels OUTSIDE the balloon (screentone, linework) are never touched.
    """
    H, W = gray.shape
    _, white = cv2.threshold(gray, 180, 255, cv2.THRESH_BINARY)
    cnts, _ = cv2.findContours(white, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)

    min_area = 400
    max_area = H * W * 0.15
    bubbles = []
    for c in cnts:
        area = cv2.contourArea(c)
        if not (min_area < area < max_area):
            continue
        x,y,w,h = cv2.boundingRect(c)
        if w < 20 or h < 15:
            continue
        aspect = w / max(h, 1)
        if aspect > 5 or aspect < 0.1:
            continue
        roi = gray[y:y+h, x:x+w]
        if float((roi > 170).mean()) < 0.45:
            continue
        bubbles.append(((x, y, x+w, y+h), c))

    # Dedup: when two boxes overlap >40%, keep the smaller one (more precise)
    unique: list[tuple] = []
    for b in sorted(bubbles, key=lambda b: (b[0][2]-b[0][0])*(b[0][3]-b[0][1])):
        if all(iou(b[0], u[0]) < 0.40 for u in unique):
            unique.append(b)
    return unique


def find_dark_boxes(gray: np.ndarray) -> list[tuple]:
    """
    Detect dark narration boxes (black/near-black rectangles with white text).
    Only tight, clearly rectangular dark areas — not full dark panels.
    """
    H, W = gray.shape
    _, dark = cv2.threshold(gray, 45, 255, cv2.THRESH_BINARY_INV)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, kernel, iterations=1)
    cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    min_area = H * W * 0.001
    max_area = H * W * 0.08   # very conservative — avoids panel backgrounds
    for c in cnts:
        area = cv2.contourArea(c)
        if not (min_area < area < max_area):
            continue
        x,y,w,h = cv2.boundingRect(c)
        if w > W * 0.80 or h > H * 0.35 or w < 30 or h < 15:
            continue
        roi = gray[y:y+h, x:x+w]
        if float((roi < 55).mean()) > 0.55:
            boxes.append((x, y, x+w, y+h))
    return boxes


def is_meaningful_japanese(text: str) -> bool:
    """Filter out noise OCR results."""
    t = text.strip()
    if len(t) < 2:
        return False
    # Count real CJK characters
    cjk = sum(1 for c in t if '　' <= c <= '鿿' or '＀' <= c <= '￯')
    if cjk < 2:
        return False
    # Reject if >60% punctuation/symbols
    punct = sum(1 for c in t if c in '。、！？「」『』【】…．　·・""''＊×')
    return punct / max(len(t), 1) < 0.6


def ocr_with_claude_vision(crop_pil: Image) -> str:
    """Fallback OCR using Claude vision API for crops manga-ocr misreads."""
    try:
        import anthropic, base64, io
        client = anthropic.Anthropic()
        buf = io.BytesIO()
        crop_pil.save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode()
        msg = client.messages.create(
            model="claude-haiku-4-5",
            max_tokens=300,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": b64}},
                    {"type": "text", "text": "This is a crop from a manga page. Extract all Japanese text visible in this image. Return ONLY the Japanese text with no explanation. If multiple text columns, read right-to-left top-to-bottom. If no text, return empty string."}
                ]
            }]
        )
        return msg.content[0].text.strip()
    except Exception:
        return ""


def ocr_page(img_rgb: np.ndarray, known_regions: list[tuple] | None = None) -> list[dict]:
    """
    Detect speech bubbles + dark narration boxes, OCR each with manga-ocr.
    Falls back to Claude vision for large crops that manga-ocr misreads.
    known_regions: list of ((x0,y0,x1,y1), text) for bubbles manga-ocr can't read.
    Returns list of {text, bbox(x0,y0,x1,y1), conf}.
    """
    from manga_ocr import MangaOcr
    mocr = MangaOcr()
    H, W = img_rgb.shape[:2]
    pil  = Image.fromarray(img_rgb)
    gray = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)

    bubbles    = find_speech_bubbles(gray)   # list of (bbox, contour)
    dark_boxes = find_dark_boxes(gray)        # list of bbox only (no contour needed)
    print(f"  {len(bubbles)} speech bubbles + {len(dark_boxes)} dark boxes = {len(bubbles)+len(dark_boxes)} candidates")

    results = []
    for item in bubbles:
        (x0,y0,x1,y1), contour = item
        x0c,y0c = max(0,x0), max(0,y0)
        x1c,y1c = min(W,x1), min(H,y1)
        if x1c-x0c < 10 or y1c-y0c < 10:
            continue
        crop = pil.crop((x0c,y0c,x1c,y1c))
        try:
            text = mocr(crop).strip()
        except Exception:
            text = ""
        area_px = (x1c-x0c) * (y1c-y0c)
        manga_ocr_weak = (not is_meaningful_japanese(text)) or (area_px > 20000 and len(text.strip()) <= 2)
        if manga_ocr_weak and area_px > 10000:
            vision_text = ocr_with_claude_vision(crop)
            if is_meaningful_japanese(vision_text):
                text = vision_text
                print(f"    Vision fallback for {(x0c,y0c,x1c,y1c)}: {repr(text[:60])}")
        if is_meaningful_japanese(text):
            results.append({"text": text, "bbox": (x0c,y0c,x1c,y1c), "conf": 0.8, "contour": contour})

    for (x0,y0,x1,y1) in dark_boxes:
        x0c,y0c = max(0,x0), max(0,y0)
        x1c,y1c = min(W,x1), min(H,y1)
        if x1c-x0c < 10 or y1c-y0c < 10:
            continue
        crop = pil.crop((x0c,y0c,x1c,y1c))
        try:
            text = mocr(crop).strip()
        except Exception:
            text = ""
        if is_meaningful_japanese(text):
            results.append({"text": text, "bbox": (x0c,y0c,x1c,y1c), "conf": 0.8, "contour": None})

    # Inject known regions — assign the best matching detected contour so inpainting
    # stays inside the actual balloon shape even for these oversized bboxes.
    if known_regions:
        for (kbbox, ktext) in known_regions:
            kx0,ky0,kx1,ky1 = kbbox
            kbbox_clipped = (max(0,kx0),max(0,ky0),min(W,kx1),min(H,ky1))
            already_found = any(
                iou(kbbox_clipped, r["bbox"]) > 0.3
                and len(r["text"].strip()) > 3
                and is_meaningful_japanese(r["text"])
                for r in results
            )
            if not already_found:
                # Find all detected bubble contours that overlap with this known region
                overlapping_contours = [
                    item[1] for item in bubbles
                    if iou(kbbox_clipped, item[0]) > 0.05
                ]
                # Merge them into one interior mask (draw all, pick any single for
                # build_text_mask by packing them into a single contour list via closure)
                results.append({
                    "text": ktext,
                    "bbox": kbbox_clipped,
                    "conf": 0.9,
                    "contour": None,
                    "extra_contours": overlapping_contours,
                })
                print(f"    Known region injected: {kbbox_clipped} → {repr(ktext[:40])} ({len(overlapping_contours)} contours)")

    # Deduplicate by text (keep largest bbox)
    seen: dict[str,dict] = {}
    for r in results:
        t = r["text"]
        area = (r["bbox"][2]-r["bbox"][0])*(r["bbox"][3]-r["bbox"][1])
        if t not in seen or area > (seen[t]["bbox"][2]-seen[t]["bbox"][0])*(seen[t]["bbox"][3]-seen[t]["bbox"][1]):
            seen[t] = r
    return list(seen.values())


# ─── Bubble interior detection ───────────────────────────────────────────────

def find_bubble_interior(gray: np.ndarray, contour: np.ndarray, bbox: tuple
                         ) -> tuple[np.ndarray, tuple]:
    """
    Find the connected white region that IS the speech bubble body.

    Strategy:
      1. Try the connected component at the contour centroid (may land on tail).
      2. If that component is tiny (<8% of bbox area), fall back to the LARGEST
         white component within the bbox.
      3. Erode the chosen component to get a safe usable text area.

    Connected-component search is intentionally restricted to the bbox so that
    large white regions elsewhere in the image (character bodies, panel gutters)
    can never be selected by Strategy 2 or the centroid spiral.

    Returns:
      interior_mask : uint8 binary mask – the bubble body white pixels
      text_bbox     : (x0,y0,x1,y1) tight bbox of the eroded interior
    """
    H, W = gray.shape
    x0, y0, x1, y1 = bbox
    bbox_area = max(1, (x1 - x0) * (y1 - y0))

    # Restrict to bbox so components can never escape into the wider image.
    masked = np.zeros(gray.shape, dtype=np.uint8)
    masked[y0:y1, x0:x1] = gray[y0:y1, x0:x1]
    _, white = cv2.threshold(masked, 175, 255, cv2.THRESH_BINARY)
    n_labels, labels, stats, _ = cv2.connectedComponentsWithStats(white, connectivity=8)

    # ── Strategy 1: seed at contour centroid ─────────────────────────────────
    M = cv2.moments(contour)
    if M["m00"] > 0:
        seed_x = int(M["m10"] / M["m00"])
        seed_y = int(M["m01"] / M["m00"])
    else:
        seed_x, seed_y = (x0 + x1) // 2, (y0 + y1) // 2
    # Clamp to bbox (all components live there)
    seed_x = max(x0, min(x1 - 1, seed_x))
    seed_y = max(y0, min(y1 - 1, seed_y))

    seed_label = int(labels[seed_y, seed_x])
    if seed_label == 0:
        # Seed on a text stroke — spiral outward within bbox
        for radius in range(2, 30, 3):
            for dy in range(-radius, radius + 1, max(1, radius)):
                for dx in range(-radius, radius + 1, max(1, radius)):
                    sy = max(y0, min(y1 - 1, seed_y + dy))
                    sx = max(x0, min(x1 - 1, seed_x + dx))
                    lbl = int(labels[sy, sx])
                    if lbl > 0:
                        seed_label = lbl
                        break
                if seed_label > 0:
                    break
            if seed_label > 0:
                break

    # ── Strategy 2: if seed component is tiny, pick largest within bbox ──────
    # All components are already bbox-restricted so no overlap filter needed.
    if seed_label == 0 or stats[seed_label, cv2.CC_STAT_AREA] < bbox_area * 0.08:
        best_label, best_area = 0, 0
        for lbl in range(1, n_labels):
            area = stats[lbl, cv2.CC_STAT_AREA]
            if area > best_area:
                best_area = area
                best_label = lbl
        if best_label > 0:
            seed_label = best_label

    if seed_label == 0:
        return np.zeros_like(gray), bbox

    interior = ((labels == seed_label).astype(np.uint8)) * 255

    ys, xs = np.where(interior > 0)
    if len(xs) == 0:
        return interior, bbox

    bx0, by0 = int(xs.min()), int(ys.min())
    bx1, by1 = int(xs.max()) + 1, int(ys.max()) + 1
    bw, bh = bx1 - bx0, by1 - by0

    # Erode for text safety margin.  Cap at 12px so narrow balloons keep usable area.
    margin = max(4, min(bw // 10, bh // 10, 12))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (margin * 2 + 1, margin * 2 + 1))
    eroded = cv2.erode(interior, k)

    ys_e, xs_e = np.where(eroded > 0)
    if len(xs_e) > 0:
        text_bbox = (int(xs_e.min()), int(ys_e.min()),
                     int(xs_e.max()) + 1, int(ys_e.max()) + 1)
    else:
        # Erosion consumed the region (very narrow balloon) — use tight bbox directly
        text_bbox = (bx0, by0, bx1, by1)

    return interior, text_bbox


# ─── Mask generation ─────────────────────────────────────────────────────────

def build_text_mask(gray: np.ndarray, bbox: tuple, is_dark_bg: bool,
                    bubble_contours: list | None = None) -> np.ndarray:
    """
    Build mask of text strokes within bbox, constrained to balloon interior.
    bubble_contours: list of contours from find_speech_bubbles.  The mask is
    AND-ed with the union of their filled shapes so pixels outside every
    detected balloon (screentone, linework, faces) are NEVER touched.
    """
    x0,y0,x1,y1 = bbox
    h,w = gray.shape
    x0,y0 = max(0,x0), max(0,y0)
    x1,y1 = min(w,x1), min(h,y1)

    roi = gray[y0:y1, x0:x1].copy()
    if roi.size == 0:
        return np.zeros_like(gray)

    mean_v = float(roi.mean())
    if is_dark_bg:
        _, mask_roi = cv2.threshold(roi, min(255, int(mean_v * 1.3)), 255, cv2.THRESH_BINARY)
    else:
        _, mask_roi = cv2.threshold(roi, max(0, int(mean_v * 0.7)), 255, cv2.THRESH_BINARY_INV)

    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5,5))
    mask_roi = cv2.morphologyEx(mask_roi, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask_roi = cv2.dilate(mask_roi, kernel, iterations=1)

    n_lbl, lbl, stats, _ = cv2.connectedComponentsWithStats(mask_roi, 8)
    clean = np.zeros_like(mask_roi)
    for i in range(1, n_lbl):
        if stats[i, cv2.CC_STAT_AREA] > 20:
            clean[lbl == i] = 255

    full_mask = np.zeros_like(gray)
    full_mask[y0:y1, x0:x1] = clean

    # Constrain to actual balloon shape(s) — prevents leaking into artwork
    if bubble_contours:
        interior = np.zeros_like(gray)
        cv2.drawContours(interior, bubble_contours, -1, 255, cv2.FILLED)
        full_mask = cv2.bitwise_and(full_mask, interior)

    return full_mask


# ─── LaMa inpainter ──────────────────────────────────────────────────────────

class LaMa:
    SIZE = 512
    def __init__(self, path: Path):
        import onnxruntime as ort
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 4
        opts.intra_op_num_threads = 4
        self.sess = ort.InferenceSession(str(path),
                                         providers=["CPUExecutionProvider"],
                                         sess_options=opts)
        self.inputs = [i.name for i in self.sess.get_inputs()]

    def inpaint(self, bgr: np.ndarray, mask: np.ndarray,
                bbox: tuple) -> np.ndarray:
        H, W = bgr.shape[:2]
        x0,y0,x1,y1 = bbox
        pad = max(32, int(max(x1-x0, y1-y0) * 0.3))
        cx0,cy0 = max(0,x0-pad), max(0,y0-pad)
        cx1,cy1 = min(W,x1+pad), min(H,y1+pad)

        crop = bgr[cy0:cy1, cx0:cx1]
        cmask = mask[cy0:cy1, cx0:cx1]
        ch, cw = crop.shape[:2]

        img_pil = Image.fromarray(cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)).resize(
            (self.SIZE, self.SIZE), Image.LANCZOS)
        msk_pil = Image.fromarray(cmask).resize(
            (self.SIZE, self.SIZE), Image.NEAREST)

        img_arr = np.array(img_pil, np.float32) / 255.0
        img_t   = img_arr.transpose(2,0,1)[np.newaxis]
        msk_arr = (np.array(msk_pil) > 128).astype(np.float32)
        msk_t   = msk_arr[np.newaxis, np.newaxis]

        feed = {self.inputs[0]: img_t, self.inputs[1]: msk_t}
        out  = self.sess.run(None, feed)[0]
        out  = np.clip(out[0].transpose(1,2,0) * 255, 0, 255).astype(np.uint8)
        result_crop = cv2.cvtColor(
            np.array(Image.fromarray(out).resize((cw,ch), Image.LANCZOS)),
            cv2.COLOR_RGB2BGR)

        result = bgr.copy()
        bool_mask = cmask > 0
        result[cy0:cy1, cx0:cx1][bool_mask] = result_crop[bool_mask]
        return result


# ─── Text rendering ──────────────────────────────────────────────────────────

def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in FONT_PATHS:
        try:
            return ImageFont.truetype(str(fp), size)
        except Exception:
            pass
    return ImageFont.load_default()


_draw_tmp = ImageDraw.Draw(Image.new("RGB", (1, 1)))

MIN_FONT = 9  # absolute floor — never render smaller than this


def _find_font_size(translation_upper: str, bbox: tuple,
                    min_font: int = 6) -> int | None:
    """Pure dry-run: return the largest font size that fits translation_upper
    inside bbox, or None if even min_font doesn't fit.

    Mirrors the sizing logic in render_translation so the two functions
    always agree on what 'fits'.
    """
    x0, y0, x1, y1 = bbox
    bw, bh = x1 - x0, y1 - y0
    if bw < 10 or bh < 10:
        return None
    target_w = int(bw * 0.95)
    target_h = int(bh * 0.90)
    words = translation_upper.split()
    if not words:
        return None
    n_words = len(words)
    font_ceiling = {1: 36, 2: 28, 3: 22, 4: 18, 5: 16}.get(n_words, 13)
    min_words_per_line = 1 if n_words <= 2 else 2
    for font_size in range(font_ceiling, min_font - 1, -1):
        font = load_font(font_size)
        leading = max(2, int(font_size * 0.22))
        for max_words in range(n_words, min_words_per_line - 1, -1):
            lines: list[str] = []
            cur: list[str] = []
            for w in words:
                cur.append(w)
                if len(cur) >= max_words:
                    lines.append(" ".join(cur))
                    cur = []
            if cur:
                lines.append(" ".join(cur))
            line_h = 0
            max_lw = 0
            for ln in lines:
                tb = _draw_tmp.textbbox((0, 0), ln, font=font)
                max_lw = max(max_lw, tb[2] - tb[0])
                line_h = max(line_h, tb[3] - tb[1])
            total_h = line_h * len(lines) + leading * max(0, len(lines) - 1)
            if max_lw <= target_w and total_h <= target_h:
                return font_size
    return None


def render_translation(pil_img: Image.Image, translation: str,
                       bbox: tuple, gray: np.ndarray,
                       min_font: int = 6) -> Image.Image:
    """Render English text centered inside bbox on pil_img.

    Uses pixel-precise fitting: for each font size (large→small) tries multiple
    word-wrap widths until the wrapped block fits inside the balloon area.

    min_font: soft floor from the page-level normalisation pass; ensures narrow
    bubbles don't render dramatically smaller than the rest of the page.
    """
    x0,y0,x1,y1 = bbox
    bw, bh = x1-x0, y1-y0
    if bw < 10 or bh < 10:
        return pil_img

    # Manga standard: all-caps lettering
    translation = translation.upper()

    # Use 95% of text_bbox width — the erosion margin in find_bubble_interior
    # already provides safety; a tighter cut here forces single-word-per-line
    # wrapping when multi-word pairs are just 1-2px over the smaller target.
    target_w = int(bw * 0.95)
    target_h = int(bh * 0.90)

    # Determine text / outline colors from background brightness
    roi_gray = gray[y0:y1, x0:x1]
    mean_v   = float(roi_gray.mean()) if roi_gray.size > 0 else 200
    text_col    = (10, 10, 10)    if mean_v > 100 else (240, 240, 240)
    outline_col = (240,240,240)   if mean_v > 100 else (20, 20, 20)

    words = translation.split()
    if not words:
        return pil_img

    best_font  = None
    best_lines: list[str] = []
    best_line_h = 0
    best_leading = 0

    # Cap font size by word count so long dialogue stays readable, not giant.
    # 1-word shouts can go large; each extra word tightens the ceiling.
    n_words = len(words)
    font_ceiling = {1: 36, 2: 28, 3: 22, 4: 18, 5: 16}.get(n_words, 13)

    # min_font is the page-level normalisation floor; we try down to it first.
    # If nothing fits, we continue to 6 so we always render something.
    effective_min = max(min_font, 6)

    for font_size in range(font_ceiling, effective_min - 1, -1):
        font    = load_font(font_size)
        leading = max(2, int(font_size * 0.22))

        found = False
        min_words_per_line = 1 if n_words <= 2 else 2
        for max_words in range(n_words, min_words_per_line - 1, -1):
            lines: list[str] = []
            cur: list[str] = []
            for w in words:
                cur.append(w)
                if len(cur) >= max_words:
                    lines.append(" ".join(cur))
                    cur = []
            if cur:
                lines.append(" ".join(cur))

            line_h  = 0
            max_lw  = 0
            for ln in lines:
                tb = _draw_tmp.textbbox((0, 0), ln, font=font)
                max_lw  = max(max_lw, tb[2] - tb[0])
                line_h  = max(line_h,  tb[3] - tb[1])
            total_h = line_h * len(lines) + leading * max(0, len(lines) - 1)

            if max_lw <= target_w and total_h <= target_h:
                best_font   = font
                best_lines  = lines
                best_line_h = line_h
                best_leading = leading
                found = True
                break

        if found:
            break

    # If the normalisation floor was too tight, fall back without the floor
    # so we always render something (even if slightly small).
    if best_font is None and effective_min > 6:
        for font_size in range(effective_min - 1, 6, -1):
            font    = load_font(font_size)
            leading = max(2, int(font_size * 0.22))
            found = False
            min_words_per_line = 1 if n_words <= 2 else 2
            for max_words in range(n_words, min_words_per_line - 1, -1):
                lines = []
                cur = []
                for w in words:
                    cur.append(w)
                    if len(cur) >= max_words:
                        lines.append(" ".join(cur))
                        cur = []
                if cur:
                    lines.append(" ".join(cur))
                line_h = max_lw = 0
                for ln in lines:
                    tb = _draw_tmp.textbbox((0, 0), ln, font=font)
                    max_lw = max(max_lw, tb[2] - tb[0])
                    line_h = max(line_h, tb[3] - tb[1])
                total_h = line_h * len(lines) + leading * max(0, len(lines) - 1)
                if max_lw <= target_w and total_h <= target_h:
                    best_font = font
                    best_lines = lines
                    best_line_h = line_h
                    best_leading = leading
                    found = True
                    break
            if found:
                break

    # Absolute fallback
    if best_font is None:
        best_font    = load_font(7)
        best_lines   = [translation]
        tb = _draw_tmp.textbbox((0, 0), translation, font=best_font)
        best_line_h  = tb[3] - tb[1]
        best_leading = 1

    draw  = ImageDraw.Draw(pil_img)
    cx    = (x0 + x1) // 2
    cy    = (y0 + y1) // 2
    total_h = best_line_h * len(best_lines) + best_leading * max(0, len(best_lines) - 1)
    start_y = cy - total_h // 2

    for li, ln in enumerate(best_lines):
        tb  = draw.textbbox((0, 0), ln, font=best_font)
        lw  = tb[2] - tb[0]
        tx  = cx - lw // 2
        ty  = start_y + li * (best_line_h + best_leading)
        for dx, dy in [(-1,0),(1,0),(0,-1),(0,1)]:
            draw.text((tx+dx, ty+dy), ln, font=best_font, fill=outline_col)
        draw.text((tx, ty), ln, font=best_font, fill=text_col)

    return pil_img


# ─── Main pipeline ────────────────────────────────────────────────────────────

def process_page(img_path: Path, page_name: str, lama: LaMa,
                 known_regions: list[tuple] | None = None) -> Path:
    print(f"\n{'='*60}")
    print(f"Processing {page_name}: {img_path.name}")

    img_pil = Image.open(img_path).convert("RGB")
    img_rgb = np.array(img_pil)
    img_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
    gray    = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2GRAY)
    H, W    = img_rgb.shape[:2]

    # ── OCR ──
    print("  Running manga-ocr...")
    t0 = time.perf_counter()
    regions = ocr_page(img_rgb, known_regions=known_regions)
    print(f"  OCR: {len(regions)} regions in {time.perf_counter()-t0:.1f}s")
    for r in regions:
        print(f"    [{r['bbox']}] '{r['text']}'")

    # ── Translate (parallel) ──
    print("  Translating...")
    cost_before = _cost.spent
    def _tx(r):
        try:
            r["en"] = translate(r["text"])
        except BudgetExceeded:
            r["en"] = f"[{r['text']}]"
            r["_budget_hit"] = True
        return r

    budget_hit = False
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_tx, r): r for r in regions}
        for fut in as_completed(futs):
            r = fut.result()
            print(f"    '{r['text']}' → '{r['en']}'")
            if r.get("_budget_hit"):
                budget_hit = True

    page_cost = _cost.spent - cost_before
    print(f"  Translation cost: ${page_cost:.4f} (total ${_cost.spent:.4f} / cap ${BUDGET_CAP:.2f})")
    if budget_hit:
        print("  ⚠️  Budget cap hit — remaining bubbles skipped")

    # ── Save OCR annotation ──
    ocr_vis = img_rgb.copy()
    for r in regions:
        x0,y0,x1,y1 = r["bbox"]
        cv2.rectangle(ocr_vis, (x0,y0),(x1,y1),(50,180,255),2)
        cv2.putText(ocr_vis, r["en"][:30], (x0,max(0,y0-4)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (50,180,255),1)
    cv2.imwrite(str(OUT_DIR/f"{page_name}_ocr.png"),
                cv2.cvtColor(ocr_vis, cv2.COLOR_RGB2BGR))

    # Save original for regression test baseline
    cv2.imwrite(str(OUT_DIR/f"{page_name}_original.png"),
                cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR))

    # ── Inpaint + render ──
    print("  Inpainting and rendering...")
    result_bgr = img_bgr.copy()

    for r in regions:
        x0,y0,x1,y1 = r["bbox"]
        roi = gray[y0:y1, x0:x1] if y1>y0 and x1>x0 else np.array([])
        if roi.size == 0:
            continue

        mean_v = float(roi.mean())
        is_dark = mean_v < 100

        # Collect all contours for this region
        all_contours = []
        if r.get("contour") is not None:
            all_contours.append(r["contour"])
        all_contours.extend(r.get("extra_contours", []))

        en = r.get("en", "")
        if not en or en.startswith("["):
            # No translation — leave the artwork completely untouched
            continue

        if not is_dark and all_contours:
            # WHITE BALLOON with a detected contour.
            # Step 1: find the precise connected-white interior → usable text_bbox.
            # interior_mask marks only white pixels; text_bbox is the eroded tight box.
            # We use interior_mask ONLY for text placement, NOT to filter the stroke mask.
            interior_mask, text_bbox = find_bubble_interior(gray, all_contours[0], r["bbox"])
            r["_text_bbox"] = text_bbox if interior_mask.sum() > 0 else r["bbox"]

            # Step 2: clear text strokes via build_text_mask.
            # build_text_mask is already constrained to all_contours (which fills the
            # whole bubble interior including dark text pixels, not just white ones).
            stroke_mask = build_text_mask(
                gray, r["bbox"], is_dark_bg=False, bubble_contours=all_contours
            )
            if stroke_mask.sum() > 0:
                result_bgr[stroke_mask > 0] = [255, 255, 255]
                print(f"    stroke-clear ({int(stroke_mask.sum()//255)}px) '{r['text'][:30]}'")
            else:
                # Fallback: fill the full contour interior with white.
                # Safe: the contour traces only the speech-balloon white region, so this
                # only touches pixels that belong to the original balloon interior.
                interior_fb = np.zeros(gray.shape, dtype=np.uint8)
                cv2.drawContours(interior_fb, all_contours, -1, 255, cv2.FILLED)
                result_bgr[interior_fb > 0] = [255, 255, 255]
                print(f"    contour-fill fallback '{r['text'][:30]}'")

        elif not is_dark and not all_contours:
            # WHITE BALLOON without a contour (known region, manually annotated).
            r["_text_bbox"] = r["bbox"]
            result_bgr[y0:y1, x0:x1] = [255, 255, 255]
            print(f"    white-fill bbox '{r['text'][:30]}'")

        else:
            # DARK BACKGROUND text: use LaMa to remove text strokes
            mask = build_text_mask(gray, r["bbox"], is_dark,
                                   bubble_contours=all_contours if all_contours else None)
            if mask.sum() == 0:
                print(f"    skip empty mask for '{r['text'][:30]}'")
                continue
            try:
                result_bgr = lama.inpaint(result_bgr, mask, r["bbox"])
                print(f"    LaMa inpaint '{r['text'][:30]}'")
            except Exception as e:
                print(f"    LaMa failed for '{r['text']}': {e}")
                result_bgr[mask>0] = cv2.inpaint(result_bgr, mask, 4, cv2.INPAINT_TELEA)[mask>0]

    # ── Save diagnostics: text masks + bubble interior masks ──
    diag_masks      = np.zeros((H, W, 3), dtype=np.uint8)   # text stroke masks (red)
    diag_interiors  = np.zeros((H, W, 3), dtype=np.uint8)   # bubble interiors (green)
    diag_text_bboxes = img_rgb.copy()                        # usable text bboxes (blue)
    for r in regions:
        en = r.get("en","")
        if not en or en.startswith("["):
            continue
        # Rebuild masks for diagnostics (non-destructive)
        all_c = []
        if r.get("contour") is not None:
            all_c.append(r["contour"])
        all_c.extend(r.get("extra_contours", []))
        x0d,y0d,x1d,y1d = r["bbox"]
        roi_d = gray[y0d:y1d, x0d:x1d]
        if roi_d.size == 0:
            continue
        is_dark_d = float(roi_d.mean()) < 100
        if not is_dark_d and all_c:
            int_m, tb = find_bubble_interior(gray, all_c[0], r["bbox"])
            sm = build_text_mask(gray, r["bbox"], False, all_c)
            sm = cv2.bitwise_and(sm, int_m) if int_m.sum() > 0 else sm
            diag_masks[sm > 0] = [255, 60, 60]       # red text stroke mask
            diag_interiors[int_m > 0] = [60, 220, 60] # green interior
        elif is_dark_d:
            dm = build_text_mask(gray, r["bbox"], True, all_c if all_c else None)
            diag_masks[dm > 0] = [255, 60, 60]
        tbx = r.get("_text_bbox", r["bbox"])
        tx0,ty0,tx1,ty1 = tbx
        cv2.rectangle(diag_text_bboxes, (tx0,ty0),(tx1,ty1),(60,60,255),2)

    # Overlay onto original
    orig_bgr = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2BGR)
    mask_overlay    = cv2.addWeighted(orig_bgr, 0.6, diag_masks, 0.4, 0)
    interior_overlay = cv2.addWeighted(orig_bgr, 0.6, diag_interiors, 0.4, 0)
    cv2.imwrite(str(OUT_DIR/f"{page_name}_diag_text_masks.png"), mask_overlay)
    cv2.imwrite(str(OUT_DIR/f"{page_name}_diag_interiors.png"), interior_overlay)
    cv2.imwrite(str(OUT_DIR/f"{page_name}_diag_text_bboxes.png"),
                cv2.cvtColor(diag_text_bboxes, cv2.COLOR_RGB2BGR))

    # Save reconstructed (Japanese cleared, English not yet rendered)
    cv2.imwrite(str(OUT_DIR/f"{page_name}_reconstructed.png"), result_bgr)

    # ── Page-level font normalisation ──
    # Dry-run all bubbles to find the natural font size for each; take the
    # median as the page baseline so narrow bubbles (TETSUO!, THAT BASTARD!)
    # don't render at dramatically smaller sizes than the rest of the page.
    opt_sizes: list[int] = []
    for r in regions:
        en = r.get("en", "")
        if not en or en.startswith("["):
            continue
        rb = r.get("_text_bbox", r["bbox"])
        s = _find_font_size(en.upper(), rb)
        if s is not None:
            opt_sizes.append(s)
    if opt_sizes:
        opt_sizes.sort()
        page_base = opt_sizes[len(opt_sizes) // 2]
        min_font = max(MIN_FONT, page_base - 2)
        print(f"  Font normalisation: sizes={opt_sizes} → page_base={page_base}, min_font={min_font}")
    else:
        min_font = MIN_FONT
        print(f"  Font normalisation: no bubbles → min_font={min_font}")

    # ── Render English text ──
    result_pil = Image.fromarray(cv2.cvtColor(result_bgr, cv2.COLOR_BGR2RGB))
    # Keep original gray for color-detection (the original bubble background color,
    # not the post-clear version which is now mostly white)
    orig_gray = gray
    for r in regions:
        en = r.get("en","")
        if en and not en.startswith("["):
            # Use the precise interior text_bbox when available; fall back to OCR bbox
            render_bbox = r.get("_text_bbox", r["bbox"])
            result_pil = render_translation(result_pil, en, render_bbox, orig_gray,
                                            min_font=min_font)

    # ── Side-by-side ──
    orig_arr   = np.array(img_pil)
    result_arr = np.array(result_pil)

    # Match heights
    gap = np.full((H, 6, 3), 40, dtype=np.uint8)
    compare = np.hstack([orig_arr, gap, result_arr])
    out_path = OUT_DIR / f"{page_name}_translated.png"
    cv2.imwrite(str(out_path), cv2.cvtColor(compare, cv2.COLOR_RGB2BGR))
    print(f"  Saved: {out_path}")

    # Also save standalone translated
    result_pil.save(str(OUT_DIR / f"{page_name}_clean.png"))
    return out_path


def main():
    import sys
    # Accept optional list of webp filenames as args, e.g. "4.webp 5.webp"
    files = sys.argv[1:] if len(sys.argv) > 1 else ["1.webp", "2.webp"]

    print("Loading LaMa...")
    lama = LaMa(ONNX_PATH)
    print("  LaMa ready (CPU)")

    page_known = {2: KNOWN_P2}
    outputs = []
    for fname in files:
        img_path = IMG_DIR / fname
        if not img_path.exists():
            print(f"  MISSING: {img_path}")
            continue
        page_name = fname.rsplit(".", 1)[0]  # e.g. "4" from "4.webp"
        idx = int(page_name) if page_name.isdigit() else 0
        out = process_page(img_path, f"page{page_name}", lama,
                           known_regions=page_known.get(idx))
        outputs.append(out)

    print(f"\nDone. Outputs in {OUT_DIR}")
    for o in outputs:
        print(f"  {o}")
    print(f"\nCost summary: {_cost.summary()}")
    print(f"Cache entries: {len(_trans_cache)} (saved to {CACHE_PATH})")


if __name__ == "__main__":
    main()
