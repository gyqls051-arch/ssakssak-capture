"""색과 치수. 싹싹김치 공통 디자인 값(2026-12-16)을 그대로 옮긴 것."""

APP_NAME = "싹싹캡처"
# 파일 속성의 제품 이름. version_info.txt, tools/installer.iss, release.yml 의 값과 같아야 한다
# (tools/check_versions.py 가 확인한다).
APP_PRODUCT_NAME = APP_NAME
# 작업 표시줄에서 창을 묶고 아이콘을 고르는 이름. tools/installer.iss의 바로가기와 같아야 한다.
APP_USER_MODEL_ID = "SsakKimchi.Capture"

COLORS = {
    "paper": "#FAF9F4",
    "field": "#FFFFFF",
    "ink": "#19181E",
    "ink_hover": "#3A3842",
    "on_ink": "#FFFFFF",
    "mute": "#615F66",
    "mute_on_ink": "#C9C7CE",
    "soft": "#EBEAE5",
    "soft_hover": "#DDDCD6",
    "mint": "#7DE2B5",
    "mint_hover": "#68CF9F",
    "error": "#AD2524",
    "success": "#115732",
    "stop": "#CE3030",
    "stop_hover": "#B32626",
    "rec": "#FF645A",
    "separator": "#C7C7BF",
    "switch_off": "#68666D",
    "input_line": "#939095",
    "disabled": "#8A888E",
    "focus": "#4934C7",
    "focus_on_ink": "#F1CDFF",
    # 잉크색에 투명도를 준 값 (#AARRGGBB)
    "line": "#2219181E",
    "line_strong": "#5019181E",
    "wash": "#1219181E",
    "line_on_ink": "#33FFFFFF",
    "clear": "transparent",
}

RADIUS = {
    "dock": 28,
    "dialog": 24,
    "hero": 24,
    "panel": 20,
    "toast": 18,
    "button": 18,
    "menu": 16,
    "input": 15,
    "image": 15,
    "swatch": 12,
}

PANEL_WIDTH = 152
PANEL_HEIGHT = 340
PANEL_GAP = 8

PALETTE_GRID_COLS = 2
PALETTE_GRID_ROWS = 4
PALETTE_MAX_VISIBLE = PALETTE_GRID_COLS * PALETTE_GRID_ROWS
PALETTE_MAX_HISTORY = 50
SWATCH_SIZE = 52

DOCK_EDGE_MARGIN = 16

ANIM_PANEL_MS = 200
ANIM_TOAST_MS = 180

TOAST_DURATION_MS = 2000
FEEDBACK_DURATION_MS = 1500
