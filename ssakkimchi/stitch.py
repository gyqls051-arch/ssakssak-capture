"""스크롤 캡처 프레임 이어붙이기 (numpy, UI 스레드 밖에서 실행).

글자·경계가 있는 픽셀만 비교한다. 단색 여백은 어디에 겹쳐도 같으므로 근거로 쓰지 않는다.
두 장에서 같은 자리에 그대로 있는 픽셀(고정 머리글, 세로선)도 움직임의 근거가 아니라서 뺀다.
가능한 이동량을 모두 채점해 가장 잘 맞는 곳을 고르고, 확신이 없으면 붙이지 않는다."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image


MIN_OVERLAP_PX = 20
PIXEL_TOLERANCE = 12      # 이 차이 이하는 같은 픽셀로 본다
EDGE_THRESHOLD = 24       # 이웃 픽셀과 이만큼 다르면 글자·경계로 본다
COARSE_COLUMNS = 48
FINE_COLUMNS = 256
CANDIDATES = 12
MIN_EDGE_PIXELS = 30
MIN_EDGE_ROWS = 8         # 우연히 겹친 가로선 한 줄만으로 붙이지 않는다
SURE_RATIO = 0.85
LIKELY_RATIO = 0.60
LIKELY_MARGIN = 0.15


@dataclass(frozen=True)
class StitchResult:
    image: Image.Image
    complete: bool         # False면 겹치는 곳을 찾지 못한 구간부터 빠졌다


def _edges(gray: np.ndarray) -> np.ndarray:
    out = np.zeros(gray.shape, dtype=bool)
    out[:, 1:] |= np.abs(gray[:, 1:] - gray[:, :-1]) > EDGE_THRESHOLD
    out[1:, :] |= np.abs(gray[1:, :] - gray[:-1, :]) > EDGE_THRESHOLD
    return out


def _static_rows_at_bottom(same: np.ndarray) -> int:
    """두 장에서 똑같은 아래쪽 줄 수 (고정 바닥글이나 여백)."""
    changed = np.flatnonzero(~same.all(axis=1))
    return same.shape[0] - 1 - int(changed[-1]) if changed.size else same.shape[0]


def _static_rows_at_top(same: np.ndarray) -> int:
    changed = np.flatnonzero(~same.all(axis=1))
    return int(changed[0]) if changed.size else same.shape[0]


def _score(a, b, ea, eb, shift: int) -> Tuple[int, int, int]:
    """(맞은 픽셀, 비교한 픽셀, 비교한 줄 수)"""
    n = a.shape[0] - shift
    union = ea[shift:] | eb[:n]
    total = int(np.count_nonzero(union))
    if total == 0:
        return 0, 0, 0
    good = union & (np.abs(a[shift:] - b[:n]) <= PIXEL_TOLERANCE)
    return int(np.count_nonzero(good)), total, int(np.count_nonzero(union.any(axis=1)))


def _pick_columns(weight: np.ndarray, count: int) -> np.ndarray:
    """경계가 있는 열 중에서 고르게 고른다."""
    useful = np.flatnonzero(weight)
    if useful.size <= count:
        return useful
    return useful[np.linspace(0, useful.size - 1, count).astype(int)]


def find_shift(prev: np.ndarray, nxt: np.ndarray) -> Tuple[Optional[int], int, bool]:
    """(아래로 스크롤된 픽셀 수 또는 None, 고정 바닥 줄 수, 제자리 화면인지)"""
    same = np.abs(prev - nxt) <= PIXEL_TOLERANCE
    footer = _static_rows_at_bottom(same)
    header = _static_rows_at_top(same)
    if header + footer >= prev.shape[0]:
        return None, 0, True

    ea_all, eb_all = _edges(prev), _edges(nxt)
    union = ea_all | eb_all
    moved = union & ~same
    in_place = np.count_nonzero(moved) <= 0.5 * np.count_nonzero(union)

    end = prev.shape[0] - footer
    a, b = prev[header:end], nxt[header:end]
    ea, eb = (ea_all & ~same)[header:end], (eb_all & ~same)[header:end]
    height = a.shape[0]
    limit = height - MIN_OVERLAP_PX
    if limit < 1:
        return None, footer, in_place

    weight = np.count_nonzero(ea, axis=0) + np.count_nonzero(eb, axis=0)

    def narrowed(count: int):
        cols = _pick_columns(weight, count)
        parts = [np.ascontiguousarray(x[:, cols]) for x in (a, b, ea, eb)]
        base = 0.05 * (np.count_nonzero(parts[2]) + np.count_nonzero(parts[3]))
        return parts, max(1.0, base)

    def ranked(parts, base, shifts) -> List[Tuple[float, float, int]]:
        out = []
        for s in shifts:
            good, total, rows = _score(*parts, s)
            if total >= MIN_EDGE_PIXELS and rows >= MIN_EDGE_ROWS:
                # 비교한 양이 적은 후보가 우연히 만점을 받지 않게 base만큼 깎는다.
                out.append((good / (total + base), good / total, s))
        # 똑같이 맞으면 더 많이 겹치는(덜 움직인) 쪽
        out.sort(key=lambda item: (-item[0], item[2]))
        return out

    coarse = ranked(*narrowed(COARSE_COLUMNS), range(1, limit + 1))
    near = sorted({s + d for _, _, s in coarse[:CANDIDATES] for d in (-1, 0, 1)
                   if 1 <= s + d <= limit})
    fine = ranked(*narrowed(FINE_COLUMNS), near)
    if not fine:
        return None, footer, in_place
    best_score, best_ratio, best = fine[0]
    if best_ratio < SURE_RATIO:
        # 움직이는 광고 등으로 일부만 맞을 때는 다른 후보보다 뚜렷하게 나아야 한다.
        rival = max((r for _, r, s in coarse if abs(s - best) > 3), default=0.0)
        if best_ratio < LIKELY_RATIO or best_ratio - rival < LIKELY_MARGIN:
            return None, footer, in_place
    return best, footer, in_place


def stitch_frames(frames: List[Image.Image]) -> Optional[StitchResult]:
    """이어붙인 결과. 한 장도 이을 수 없으면 None."""
    if not frames:
        return None
    last = frames[0].convert("RGB")
    last_gray = np.asarray(last.convert("L"), dtype=np.int16)
    strips = [np.asarray(last)]
    joined, complete = 1, True
    for frame in frames[1:]:
        if frame.size != last.size:
            complete = False
            continue
        rgb = frame.convert("RGB")
        gray = np.asarray(rgb.convert("L"), dtype=np.int16)
        shift, footer, in_place = find_shift(last_gray, gray)
        if shift is None:
            # 이 장은 건너뛰고 마지막으로 이은 장과 다음 장을 다시 맞춰 본다.
            if not in_place:
                complete = False
            continue
        pixels = np.asarray(rgb)
        height = pixels.shape[0]
        # 고정 바닥글은 앞 장에서 걷어 내고 새 장의 것을 맨 끝에만 둔다.
        remove = footer
        while remove and strips:
            if strips[-1].shape[0] <= remove:
                remove -= strips.pop().shape[0]
            else:
                strips[-1] = strips[-1][:-remove]
                remove = 0
        strips.append(pixels[height - footer - shift:])
        last_gray = gray
        joined += 1
        complete = True
    if joined < 2:
        return None
    return StitchResult(Image.fromarray(np.vstack(strips)), complete)
