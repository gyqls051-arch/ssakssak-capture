"""스크롤 캡처 프레임 이어붙이기 (numpy, UI 스레드 밖에서 실행).

글자·경계가 있는 픽셀만 비교한다. 단색 여백은 어디에 겹쳐도 같으므로 근거로 쓰지 않는다.
두 장에서 같은 자리에 그대로 있는 픽셀(고정 머리글, 세로선)도 움직임의 근거가 아니라서 뺀다.

가능한 이동량을 모두 채점하고, 하나로 확정될 때만 겹친 부분을 뺀다. 번호만 다른 목록처럼
다른 이동량도 비슷하게 맞으면 어긋난 픽셀이 뚜렷하게 적은 쪽만 믿는다.
확정할 수 없으면 아무것도 버리지 않는다: 그 장을 통째로 아래에 두고, 사이에 선을 긋고,
complete=False로 알린다."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

import numpy as np
from PIL import Image


MIN_OVERLAP_PX = 20
MIN_OVERLAP_RATIO = 0.25  # 겹친 높이가 이보다 작으면 비슷한 줄 몇 개가 우연히 맞았을 수 있다
STILL_BANDS = 10
PIXEL_TOLERANCE = 12      # 이 차이 이하는 같은 픽셀로 본다
EDGE_THRESHOLD = 24       # 이웃 픽셀과 이만큼 다르면 글자·경계로 본다
COARSE_COLUMNS = 48
FINE_COLUMNS = 256
CANDIDATES = 12
MAX_RIVALS = 40
MIN_EDGE_PIXELS = 30
MIN_EDGE_ROWS = 8         # 우연히 겹친 가로선 한 줄만으로 붙이지 않는다
SURE_RATIO = 0.85
LIKELY_RATIO = 0.60
LIKELY_MARGIN = 0.15
# 다른 이동량도 LIKELY_RATIO 이상 맞는 화면(목록·표·무늬)에서 더 요구하는 것
EXACT_ERROR = 0.0005      # 이보다 적게 어긋나면 사실상 똑같다
SAME_VALUES_MIN_OVERLAP = 0.6  # 값이 몇 가지뿐인 목록은 여러 줄도 우연히 맞는다
REPEAT_MAX_ERROR = 0.02   # 이보다 어긋나면 비슷한 다른 줄일 수 있다
CLEARLY_BETTER = 3        # 다음 후보보다 어긋난 비율이 이 배수만큼 적어야 한다

SCROLLBAR_PX = 24         # 오른쪽 끝의 스크롤 막대는 내용과 다르게 움직이므로 비교하지 않는다

RECENT_SEGMENTS = 3
SEAM_PX = 6
SEAM_COLOR = (255, 140, 0)


@dataclass(frozen=True)
class StitchResult:
    image: Image.Image
    complete: bool         # False면 겹치는 곳을 확정하지 못해 선을 긋고 통째로 이은 곳이 있다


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


def _score(a, b, ea, eb, shift: int) -> Tuple[int, int, np.ndarray]:
    """(맞은 픽셀, 비교한 픽셀, 비교한 줄인지)"""
    n = a.shape[0] - shift
    union = ea[shift:] | eb[:n]
    rows = union.any(axis=1)
    good = union & (np.abs(a[shift:] - b[:n]) <= PIXEL_TOLERANCE)
    return int(np.count_nonzero(good)), int(np.count_nonzero(union)), rows


def _enough(total: int, rows: np.ndarray) -> bool:
    return total >= MIN_EDGE_PIXELS and np.count_nonzero(rows) >= MIN_EDGE_ROWS


def _pick_columns(weight: np.ndarray, count: int) -> np.ndarray:
    """경계가 있는 열 중에서 고르게 고른다."""
    useful = np.flatnonzero(weight)
    if useful.size <= count:
        return useful
    return useful[np.linspace(0, useful.size - 1, count).astype(int)]


def _is_in_place(same: np.ndarray, union: np.ndarray) -> bool:
    """스크롤 없이 일부만 바뀐 화면인지 (깜빡임, 움직이는 광고).

    고정된 옆 메뉴나 날짜처럼 그대로인 글자가 많아도, 바뀐 곳이 위아래로 널리 퍼져 있으면 스크롤로 본다."""
    moved = union & ~same
    bands = [(m.any(), u.any()) for m, u in zip(np.array_split(moved, STILL_BANDS), np.array_split(union, STILL_BANDS))]
    return sum(m for m, _ in bands) < 0.6 * sum(u for _, u in bands)


@dataclass(frozen=True)
class _Candidate:
    shift: int
    ratio: float      # 움직인 픽셀만 비교해 맞은 비율
    moved: int        # 움직인 픽셀 중 비교한 수
    error: float      # 움직인 픽셀이 어긋난 비율 (EXACT_ERROR 이하는 0)
    full_error: float # 우연히 같은 자리에 같은 값이 온 픽셀까지 넣었을 때
    rows: np.ndarray


# find_shift가 돌려주는 종류
MOVED, STILL, AMBIGUOUS, UNKNOWN = "moved", "still", "ambiguous", "unknown"


def find_shift(prev: np.ndarray, nxt: np.ndarray) -> Tuple[str, int, int]:
    """(종류, 아래로 스크롤된 픽셀 수, 고정 바닥 줄 수)

    MOVED: 이동량이 확실함 · STILL: 스크롤 없이 일부만 바뀜
    AMBIGUOUS: 똑같이 맞는 곳이 여럿이라 고를 수 없음 · UNKNOWN: 맞는 곳이 없거나 확신할 수 없음"""
    same = np.abs(prev - nxt) <= PIXEL_TOLERANCE
    footer = _static_rows_at_bottom(same)
    header = _static_rows_at_top(same)
    if header + footer >= prev.shape[0]:
        return STILL, 0, 0

    ea_all, eb_all = _edges(prev), _edges(nxt)
    unsure = STILL if _is_in_place(same, ea_all | eb_all) else UNKNOWN

    end = prev.shape[0] - footer
    a, b, same = prev[header:end], nxt[header:end], same[header:end]
    height = a.shape[0]
    limit = height - MIN_OVERLAP_PX
    if limit < 1:
        return unsure, 0, footer
    # full: 바뀐 곳이 하나도 없는 열(고정된 옆 메뉴, 세로선)만 뺀 것
    live = ~same.all(axis=0)
    if live[:-SCROLLBAR_PX].any():
        live[-SCROLLBAR_PX:] = False
    fa, fb = ea_all[header:end] & live, eb_all[header:end] & live
    ea, eb = fa & ~same, fb & ~same
    weight = np.count_nonzero(fa, axis=0) + np.count_nonzero(fb, axis=0)

    def narrowed(count: int):
        cols = _pick_columns(weight, count)
        return [np.ascontiguousarray(x[:, cols]) for x in (a, b, ea, eb, fa, fb)]

    def base(x, y) -> float:
        # 비교한 양이 적은 후보가 우연히 만점을 받지 않게 이만큼 깎는다.
        return max(1.0, 0.05 * (np.count_nonzero(x) + np.count_nonzero(y)))

    ca, cb, cea, ceb, cfa, cfb = narrowed(COARSE_COLUMNS)
    coarse = []   # (깎은 점수, 비율, 이동량)
    shifts: dict = {}
    passes = [(cea, ceb)]
    if np.count_nonzero(cea) < 0.9 * np.count_nonzero(cfa):
        passes.append((cfa, cfb))  # 같은 자리에 같은 값이 많이 온 목록
    for x, y in passes:
        cut, ranked = base(x, y), []
        for s in range(1, limit + 1):
            good, total, rows = _score(ca, cb, x, y, s)
            if _enough(total, rows):
                ranked.append((good / (total + cut), good / total, s))
        # 많이 맞은 순으로 몇 개, 그리고 비율이 높은 후보는 겹침이 작아도 모두 경쟁에 넣는다.
        # 번호만 다른 목록에서는 정답이 겹침 큰 가짜보다 점수가 낮을 수 있다.
        by_score = sorted(ranked, key=lambda item: (-item[0], item[2]))[:CANDIDATES]
        by_ratio = sorted((c for c in ranked if c[1] >= LIKELY_RATIO), key=lambda item: (-item[1], item[2]))
        shifts.update(dict.fromkeys(s for _, _, s in by_score + by_ratio[:MAX_RIVALS]))
        coarse = coarse or ranked

    if len(shifts) > 6:
        # 뚜렷하게 안 맞는 후보를 먼저 걸러 시간을 아낀다.
        ma, mb, mea, meb, mfa, mfb = narrowed(FINE_COLUMNS)
        rough = []
        for s in shifts:
            ratios = [good / total for good, total, _ in (_score(ma, mb, mea, meb, s), _score(ma, mb, mfa, mfb, s))
                      if total]
            rough.append((max(ratios, default=0.0), s))
        rough.sort(key=lambda item: -item[0])
        shifts = [s for i, (ratio, s) in enumerate(rough) if i < 3 or ratio >= 0.5]

    # 번호처럼 좁은 차이를 놓치지 않게 마지막 비교는 경계가 있는 열을 모두 쓴다.
    xa, xb, xea, xeb, xfa, xfb = narrowed(a.shape[1])
    cut, fine = base(xea, xeb), []
    for s in shifts:
        good, total, rows = _score(xa, xb, xea, xeb, s)
        full_good, full_total, _ = _score(xa, xb, xfa, xfb, s)
        if _enough(total, rows):
            fine.append((good / (total + cut), _Candidate(
                s, good / total, total, _error(good, total), _error(full_good, full_total), rows)))
    if not fine:
        return unsure, 0, footer
    rivals = [c for _, c in fine if c.ratio >= LIKELY_RATIO]
    similar = [c.shift for _, c in fine if max(c.ratio, 1 - c.full_error) >= LIKELY_RATIO]
    # 대부분이 제자리에 그대로면 옆 메뉴이거나, 비슷한 줄이 딱 맞게 움직인 것이다. 구별할 수 없으니 엄격하게 본다.
    mostly_unchanged = np.count_nonzero(ea) < 0.5 * np.count_nonzero(ea_all[header:end])
    if not rivals or not (mostly_unchanged or max(similar) - min(similar) > 3):
        best = min(fine, key=lambda item: (-item[0], item[1].shift))[1]
        if best.ratio < SURE_RATIO:
            # 움직이는 광고 등으로 일부만 맞을 때는 다른 후보보다 뚜렷하게 나아야 한다.
            other = max((r for _, r, s in coarse if abs(s - best.shift) > 3), default=0.0)
            if best.ratio < LIKELY_RATIO or best.ratio - other < LIKELY_MARGIN:
                return unsure, 0, footer
        # 글 한 줄만 겹쳤다면 같은 낱말이 우연히 맞은 것일 수 있다.
        if height - best.shift < MIN_OVERLAP_RATIO * height or not _more_than_one_line(best.rows):
            return unsure, 0, footer
        return MOVED, best.shift, footer

    # 비슷한 줄이 되풀이되는 화면: 어긋난 비율이 가장 작은 쪽, 같으면 많이 비교한 쪽
    best = min(rivals, key=lambda c: (c.error, c.full_error, -c.moved))
    overlap = height - best.shift
    needed = MIN_OVERLAP_RATIO
    if _unique_rows(xa, xfa, best.shift) < MIN_EDGE_ROWS:
        needed = SAME_VALUES_MIN_OVERLAP
    if best.error > REPEAT_MAX_ERROR or overlap < needed * height:
        return unsure, 0, footer
    for other in rivals:
        if other is best:
            continue
        if best.error == 0 and other.error == 0:
            # 같은 값이 이어지거나 무늬가 똑같으면 얼마나 움직였는지 고를 수 없다.
            # 비교한 양이 훨씬 적은 후보는 몇 줄이 우연히 맞은 것으로 본다.
            if other.moved * 4 >= best.moved and other.full_error <= CLEARLY_BETTER * best.full_error:
                return AMBIGUOUS, 0, footer
        elif abs(other.shift - best.shift) > 3 and other.error < CLEARLY_BETTER * best.error:
            return unsure, 0, footer
    return MOVED, best.shift, footer


def changed_in_place(prev: Image.Image, nxt: Image.Image) -> bool:
    """스크롤 없이 한자리만 바뀌었는지. 오른쪽 스크롤 막대는 보지 않는다."""
    a, b = (np.asarray(x.convert("L"), dtype=np.int16)[:, :-SCROLLBAR_PX] for x in (prev, nxt))
    if not _is_in_place(np.abs(a - b) <= PIXEL_TOLERANCE, _edges(a) | _edges(b)):
        return False
    # 고정된 옆 메뉴 곁에 글이 몇 줄뿐이면 스크롤해도 한자리만 바뀐다. 이동량이 확실하면 스크롤이다.
    return find_shift(a, b)[0] == STILL


def _error(good: int, total: int) -> float:
    bad = total - good
    return 0.0 if bad <= EXACT_ERROR * total else bad / total


def _more_than_one_line(rows: np.ndarray) -> bool:
    """비교한 줄이 두 덩어리(글 두 줄) 이상이거나 그림처럼 높은지."""
    at = np.flatnonzero(rows)
    return at[-1] - at[0] >= 40 or bool(np.count_nonzero(np.diff(at) > 3))


def _unique_rows(a: np.ndarray, ea: np.ndarray, shift: int) -> int:
    """겹친 부분에서, 앞 장에 한 번만 나오는 (번호처럼 구별되는) 픽셀 줄 수."""
    rows = [row.tobytes() for row in a]
    count = Counter(rows)
    return sum(1 for y in range(shift, len(rows)) if count[rows[y]] == 1 and ea[y].any())


@dataclass
class _Segment:
    """겹침이 확정된 장들을 이은 한 덩어리. 위치는 첫 장의 맨 위가 0이다."""
    strips: List[np.ndarray]
    gray: np.ndarray       # 마지막으로 위치를 안 장
    at: int = 0            # 그 장의 위치
    low_gray: np.ndarray = field(default=None)
    low: int = 0           # 가장 아래까지 간 장의 위치

    def __post_init__(self) -> None:
        self.low_gray = self.gray

    def add(self, pixels: np.ndarray, gray: np.ndarray) -> Optional[bool]:
        """이었으면 True, 스크롤 없이 일부만 바뀐 장이면 False, 겹침을 확정하지 못하면 None."""
        still = False
        known = [(self.gray, self.at)]
        if self.low != self.at:
            known.append((self.low_gray, self.low))
        for ref, at in known:
            kind, shift, footer = find_shift(ref, gray)
            if kind == MOVED:
                self._extend(pixels, gray, at + shift, footer)
                return True
            still = still or kind == STILL
            if kind != UNKNOWN:
                continue
            kind, back, _ = find_shift(gray, ref)
            if kind == MOVED and at >= back:
                self.gray, self.at = gray, at - back  # 위로 되돌아감: 이미 담은 내용
                return True
        return False if still else None

    def _extend(self, pixels: np.ndarray, gray: np.ndarray, at: int, footer: int) -> None:
        self.gray, self.at = gray, at
        new = at - self.low
        if new <= 0:
            return
        height = pixels.shape[0]
        # 고정 바닥글은 앞 장에서 걷어 내고 새 장의 것을 맨 끝에만 둔다.
        remove = footer
        while remove and self.strips:
            if self.strips[-1].shape[0] <= remove:
                remove -= self.strips.pop().shape[0]
            else:
                self.strips[-1] = self.strips[-1][:-remove]
                remove = 0
        self.strips.append(pixels[height - footer - new:])
        self.low_gray, self.low = gray, at


def stitch_frames(frames: List[Image.Image],
                  cancelled: Callable[[], bool] = lambda: False) -> Optional[StitchResult]:
    """이어붙인 결과. 스크롤된 장이 없거나 취소되면 None."""
    if not frames:
        return None
    size = frames[0].size
    segments: List[_Segment] = []
    active = 0             # 마지막으로 위치를 안 덩어리
    for frame in frames:
        if cancelled():
            return None
        if frame.size != size:
            continue  # 같은 영역만 찍으므로 생기지 않는다
        rgb = frame.convert("RGB")
        gray = np.asarray(rgb.convert("L"), dtype=np.int16)
        pixels = np.asarray(rgb)
        # 지금 덩어리, 그다음 최근 덩어리(건너뛰었다가 돌아온 경우) 순으로 맞춰 본다.
        order = sorted(range(len(segments)), key=lambda i: (i != active, -i))[:RECENT_SEGMENTS]
        for i in order:
            added = segments[i].add(pixels, gray)
            if added:
                active = i
            if added or (added is False and i == active):
                break
        else:
            segments.append(_Segment([pixels], gray))
            active = len(segments) - 1
    if len(segments) == 1 and segments[0].low == 0:
        return None
    seam = np.full((SEAM_PX, size[0], 3), SEAM_COLOR, dtype=np.uint8)
    strips: List[np.ndarray] = []
    for segment in segments:
        strips += [seam, *segment.strips] if strips else segment.strips
    return StitchResult(Image.fromarray(np.vstack(strips)), len(segments) == 1)
