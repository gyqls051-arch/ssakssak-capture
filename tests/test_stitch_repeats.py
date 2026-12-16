"""비슷한 줄이 반복되는 화면: 내용을 버리지 않고, 확신이 없으면 완료라고 하지 않는다."""
import random

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from ssakkimchi.stitch import stitch_frames

WIDTH, VIEW, HEIGHT = 600, 400, 1600
FONT = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 14)


def blank(height=HEIGHT, color="white"):
    page = Image.new("RGB", (WIDTH, height), color)
    return page, ImageDraw.Draw(page)


def numbered(pitch=40):
    page, draw = blank()
    for i, y in enumerate(range(0, HEIGHT, pitch)):
        draw.text((20, y + 8), f"항목 {i:03d} 같은 설명이 이어지는 줄입니다 · 확인", font=FONT, fill="black")
        draw.line((0, y, WIDTH, y), fill=(200, 200, 200))
    return page


def table():
    page, draw = blank()
    rng = random.Random(3)
    for i, y in enumerate(range(0, HEIGHT, 25)):
        if i % 2:
            draw.rectangle((0, y, WIDTH, y + 24), fill=(245, 245, 245))
        for x, text in ((10, str(i + 1)), (120, "2026-12-16"), (300, rng.choice(["완료", "대기", "취소"])),
                        (450, f"{rng.randrange(1000, 9999)}원")):
            draw.text((x, y + 3), text, font=FONT, fill="black")
            draw.line((x - 6, y, x - 6, y + 25), fill=(180, 180, 180))
        draw.line((0, y, WIDTH, y), fill=(180, 180, 180))
    return page


def statuses():
    """번호 없이 몇 가지 값만 되풀이되는 목록."""
    page, draw = blank()
    rng = random.Random(5)
    for y in range(0, HEIGHT, 32):
        draw.text((20, y + 6), rng.choice(["완료", "대기", "취소"]), font=FONT, fill="black")
        draw.line((0, y, WIDTH, y), fill=(180, 180, 180))
    return page


def chat():
    page, draw = blank(color=(178, 199, 217))
    rng, y, i = random.Random(9), 10, 0
    while y < HEIGHT - 50:
        text = rng.choice(["네", "네 알겠습니다", "확인했어요", "ㅋㅋㅋ", "지금 보내 드릴게요"])
        left = rng.random() < .5
        width = 24 + 15 * len(text)
        x = 20 if left else WIDTH - 20 - width
        draw.rounded_rectangle((x, y, x + width, y + 30), 8, fill="white" if left else (254, 229, 0))
        draw.text((x + 12, y + 6), text, font=FONT, fill="black")
        draw.text((x + width + 6 if left else x - 60, y + 12), f"오후 {3 + i // 30}:{i % 60:02d}", font=FONT,
                  fill=(90, 90, 90))
        y, i = y + 44, i + 1
    return page


def pattern():
    page, draw = blank()
    for y in range(0, HEIGHT, 40):
        for x in range(0, WIDTH, 40):
            if (x + y) // 40 % 2:
                draw.rectangle((x, y, x + 39, y + 39), fill=(60, 90, 160))
    return page


PAGES = {"numbered": numbered, "table": table, "statuses": statuses, "chat": chat, "pattern": pattern}
HEADER, FOOTER = 48, 36


def views(page, step, bars=False):
    out = []
    for y in range(0, page.height - VIEW + 1, step):
        frame = page.crop((0, y, WIDTH, y + VIEW))
        if bars:
            draw = ImageDraw.Draw(frame)
            draw.rectangle((0, 0, WIDTH, HEADER - 1), fill=(20, 60, 120))
            draw.text((20, 14), "고정 머리글", font=FONT, fill="white")
            draw.rectangle((0, VIEW - FOOTER, WIDTH, VIEW), fill=(230, 230, 230))
            draw.text((20, VIEW - 28), "메시지 입력", font=FONT, fill="black")
        out.append(frame)
    return out


def rows(image):
    return [r.tobytes() for r in np.asarray(image.convert("RGB"))]


def missing_rows(frames, result, bars=False):
    """찍은 화면에 있었는데 결과에 없는 줄. 순서까지 보려고 3줄씩 묶어 센다."""
    def groups(lines):
        return {b"".join(lines[i:i + 3]) for i in range(len(lines) - 2)}
    have, lost = groups(rows(result.image)), 0
    for frame in frames:
        lines = rows(frame)
        if bars:
            lines = lines[HEADER:VIEW - FOOTER]
        lost += len(groups(lines) - have)
    return lost


@pytest.mark.parametrize("bars", [False, True], ids=["plain", "header"])
@pytest.mark.parametrize("step", [40, 75, 110, 200, 290])
@pytest.mark.parametrize("name", list(PAGES))
def test_nothing_is_lost_and_complete_means_complete(name, step, bars):
    page = PAGES[name]()
    frames = views(page, step, bars)
    seen = page.crop((0, 0, WIDTH, (len(frames) - 1) * step + VIEW))
    result = stitch_frames(frames)
    if result is None:  # 완전히 같은 무늬가 딱 맞게 움직이면 움직인 줄 알 수 없다
        assert name == "pattern" and step in (40, 200)
        return
    assert missing_rows(frames, result, bars) == 0
    if result.complete:
        assert result.image.size == seen.size
        got, want = np.asarray(result.image), np.asarray(seen)
        end = -FOOTER if bars else None
        start = HEADER if bars else 0
        assert np.array_equal(got[start:end], want[start:end])
    if name in ("numbered", "table") and step <= 200:
        assert result.complete  # 번호로 구별되는 목록은 제대로 이어져야 한다


def test_reported_case_1000px_list_is_not_cut():
    page = numbered().crop((0, 0, WIDTH, 1000))
    for step in (100, 150, 200, 300):
        frames = [page.crop((0, y, WIDTH, y + VIEW)) for y in range(0, 601, step)]
        result = stitch_frames(frames)
        assert missing_rows(frames, result) == 0
        assert not result.complete or result.image.height == 1000


def test_gap_in_a_repeating_list_is_reported():
    """너무 빨리 넘겨 겹치는 곳이 없으면, 비슷한 줄에 잘못 맞추지 않는다."""
    page = numbered()
    frames = [page.crop((0, y, WIDTH, y + VIEW)) for y in (0, 120, 900, 1020)]
    result = stitch_frames(frames)
    assert not result.complete and missing_rows(frames, result) == 0


def test_scrolling_up_in_a_repeating_list_adds_nothing():
    page = numbered()
    frames = [page.crop((0, y, WIDTH, y + VIEW)) for y in (0, 120, 240, 80, 360)]
    result = stitch_frames(frames)
    assert result.complete
    assert np.array_equal(np.asarray(result.image), np.asarray(page.crop((0, 0, WIDTH, 760))))


@pytest.mark.parametrize("step", [80, 110, 200])
def test_moving_scrollbar_does_not_hide_the_match(step):
    page = numbered()
    frames = views(page, step)
    for i, frame in enumerate(frames):
        draw = ImageDraw.Draw(frame)
        draw.rectangle((WIDTH - 16, 0, WIDTH, VIEW), fill=(240, 240, 240))
        draw.rectangle((WIDTH - 14, 4 + i * step // 4, WIDTH - 3, 104 + i * step // 4), fill=(130, 130, 130))
    result = stitch_frames(frames)
    height = (len(frames) - 1) * step + VIEW
    assert result.complete and result.image.height == height
    assert np.array_equal(np.asarray(result.image)[:, :-16], np.asarray(page)[:height, :-16])


def test_scroll_beside_a_fixed_sidebar_is_not_ignored():
    page = numbered()
    frames = []
    for frame in views(page, 110):
        draw = ImageDraw.Draw(frame)
        draw.rectangle((330, 0, WIDTH, VIEW), fill=(240, 240, 245))
        for i in range(0, VIEW, 16):
            draw.text((340, i), "고정된 옆 메뉴 글자 글자 글자", font=FONT, fill="black")
        frames.append(frame)
    result = stitch_frames(frames)
    assert result.image.height >= (len(frames) - 1) * 110 + VIEW


def test_random_scrolling_never_loses_rows():
    """불규칙한 간격 · 되돌아가기 · 건너뛰기를 섞어도 찍힌 줄은 모두 남는다."""
    pages = {name: make() for name, make in PAGES.items()}
    for seed in range(40):
        rng = random.Random(seed)
        name, bars, at = rng.choice(list(pages)), rng.random() < .5, [0]
        for _ in range(6):
            move = rng.choice([rng.randint(5, 300), rng.choice([25, 32, 40, 44]) * rng.randint(1, 7)])
            kind = rng.random()
            y = at[-1] + (move if kind < .8 else -move if kind < .92 else rng.randint(350, 900))
            if 0 <= y <= HEIGHT - VIEW and y != at[-1]:
                at.append(y)
        frames = [views(pages[name].crop((0, y, WIDTH, y + VIEW)), 1, bars)[0] for y in at]
        result = stitch_frames(frames)
        if result is None:
            assert name == "pattern" or len(frames) < 2, (seed, name, at)
            continue
        assert missing_rows(frames, result, bars) == 0, (seed, name, at)
        assert not result.complete or result.image.height == max(at) + VIEW, (seed, name, at)
