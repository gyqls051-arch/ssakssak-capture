"""스크롤 캡처 이어붙이기: 여백이 많아도 내용이 잘리지 않아야 한다."""
import random

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from ssakkimchi.stitch import SEAM_PX, stitch_frames

WIDTH, VIEW = 900, 700
WORDS = "스크롤 캡처 긴 페이지 여백 문단 내용 이어붙이기 사진 글자 배경 화면 저장 목록 제목 확인".split()


def make_page(height, line_gap, words_per_line, dark=False):
    rng = random.Random(7)
    page = Image.new("RGB", (WIDTH, height), (24, 24, 27) if dark else "white")
    draw = ImageDraw.Draw(page)
    font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 15)
    y = 12
    while y < height - 20:
        text = " ".join(rng.choice(WORDS) for _ in range(rng.randint(1, words_per_line)))
        draw.text((40, y), text, font=font, fill=(230, 230, 230) if dark else (40, 40, 40))
        y += line_gap
    return page


def scroll(page, step, count):
    return [page.crop((0, i * step, WIDTH, i * step + VIEW)) for i in range(count + 1)]


def assert_same(image, expected):
    assert image.size == expected.size
    assert np.array_equal(np.asarray(image), np.asarray(expected))


# 실사용 점검 표: 글 빽빽 · 보통 본문 · 성긴 목록 × 120 · 300 스크롤
@pytest.mark.parametrize("gap,words", [(20, 16), (34, 9), (90, 3)], ids=["dense", "normal", "sparse"])
@pytest.mark.parametrize("step,count,height", [(120, 12, 2140), (300, 4, 1900)])
@pytest.mark.parametrize("dark", [False, True])
def test_joined_page_equals_the_original(gap, words, step, count, height, dark):
    page = make_page(height, gap, words, dark)
    result = stitch_frames(scroll(page, step, count))
    assert result.complete
    assert_same(result.image, page)


def test_fixed_header_and_footer_appear_once():
    page = make_page(1900, 34, 9)
    frames = []
    for frame in scroll(page, 150, 8):
        draw = ImageDraw.Draw(frame)
        draw.rectangle((0, 0, WIDTH, 59), fill=(20, 60, 120))
        draw.text((30, 20), "고정 머리글", fill="white")
        draw.rectangle((0, VIEW - 40, WIDTH, VIEW), fill=(230, 230, 230))
        draw.text((30, VIEW - 30), "고정 바닥글", fill="black")
        frames.append(frame)
    result = stitch_frames(frames)
    assert result.complete and result.image.size == (WIDTH, 1900)
    got, want = np.asarray(result.image), np.asarray(page)
    assert np.array_equal(got[60:-40], want[60:-40])
    assert np.array_equal(got[-40:], np.asarray(frames[-1])[-40:])


def test_moving_advert_does_not_break_the_join():
    page = make_page(1300, 34, 9)
    frames = scroll(page, 120, 5)
    for i, frame in enumerate(frames):
        draw = ImageDraw.Draw(frame)
        draw.rectangle((700, 200, 880, 320), fill=(40 * i, 90, 200 - 30 * i))
        draw.text((710 + 8 * i, 250), f"광고 {i} 특가", fill="white")
    result = stitch_frames(frames)
    assert result.complete and result.image.size == (WIDTH, 1300)


def test_missing_overlap_is_reported_instead_of_joined():
    page = make_page(4000, 34, 9)
    good = [page.crop((0, y, WIDTH, y + VIEW)) for y in (0, 200)]
    far = [page.crop((0, y, WIDTH, y + VIEW)) for y in (2000, 2200)]
    result = stitch_frames(good + far)
    assert not result.complete
    # 이어지지 않는 두 부분을 모두 남기고 사이에 선을 긋는다
    assert result.image.size == (WIDTH, 900 + SEAM_PX + 900)
    assert_same(result.image.crop((0, 0, WIDTH, 900)), page.crop((0, 0, WIDTH, 900)))
    assert_same(result.image.crop((0, 900 + SEAM_PX, WIDTH, 1800 + SEAM_PX)), page.crop((0, 2000, WIDTH, 2900)))
    pair = stitch_frames([good[0], far[0]])
    assert not pair.complete and pair.image.height == 2 * VIEW + SEAM_PX


def test_frame_without_scroll_adds_nothing():
    page = make_page(1100, 34, 9)
    frames = scroll(page, 200, 2)
    blink = frames[-1].copy()
    ImageDraw.Draw(blink).rectangle((300, 300, 420, 340), fill="black")
    result = stitch_frames([*frames, blink])
    assert result.complete
    assert_same(result.image, page)


def test_scrolling_back_up_keeps_the_page():
    page = make_page(1300, 34, 9)
    frames = scroll(page, 200, 3)
    result = stitch_frames([*frames[:3], frames[1], frames[3]])
    assert result.complete
    assert_same(result.image, page)
