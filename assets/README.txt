[종료 팝업 배너 넣는 법]

앱을 끌 때 뜨는 팝업 배너입니다. 두 가지 방법 중 편한 걸로 세팅하세요.

■ 방법 1) 이미지 배너
지금 배너는 promo/popup_exit.png (720×540)이며 앱 파일에 들어 있어 인터넷이 없어도 보입니다.
바꾸려면 같은 이름으로 덮어쓴 뒤 package.bat 를 다시 실행하세요.
- 다이얼로그 가로 520px에 맞춰 비율 그대로 줄입니다. 작은 화면에서는 더 줄입니다.
- 이미지를 읽을 수 없을 때만 텍스트 카드를 표시합니다.

■ 방법 2) 문구/링크/표시여부 바꾸기
ssakkimchi/exit_ad.py 맨 위 "★배너 설정★" 블록만 고치면 됩니다 (코드 지식 불필요):
- BANNER_ENABLED  : False 로 두면 종료 팝업을 아예 안 띄움
- BANNER_IMAGE    : 배너 이미지 파일 (assets 기준, 기본 promo/popup_exit.png)
- BANNER_URL      : 배너/버튼 클릭 시 열 주소. ""(빈값)이면 클릭/버튼 없는 단순 안내 배너
- BANNER_TITLE / BANNER_SUBTITLE / BANNER_DESC : 텍스트 카드 문구 (이미지 없을 때)
- BANNER_BUTTON   : 방문 버튼 문구
- BANNER_ACCENT   : 버튼/포인트 색 (예 "#4f46e5")

※ 현재 기본값은 OFFCUT STUDIO 추천 배너입니다 (URL: https://www.offcut.dev/).
   링크는 원격 promo.json 으로 바꿀 수 없습니다.
