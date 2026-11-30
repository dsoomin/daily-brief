# daily-brief

매일 오전 7:30(KST) Claude 예약 작업이 경제·금융·기업 뉴스 브리핑을 이 저장소에 올리고, GitHub Pages로 공개합니다.

- 웹사이트: https://dsoomin.github.io/daily-brief/
- `briefs/YYYY-MM-DD.html` — 날짜별 브리핑
- `latest.json` — 오늘 브리핑의 제목·요약·링크 (이 파일이 바뀌면 카톡 발송)
- `index.html` — 오늘 브리핑 + 지난 브리핑 목록 (`python3 scripts/build_index.py`로 생성)
- `.github/workflows/kakao.yml` — `latest.json`이 올라오면 카카오톡 "나에게 보내기"로 제목·요약·링크 발송

## 카카오 토큰 갱신
카카오가 새 refresh token을 발급하면 Actions 로그에 경고가 뜹니다. 그때 카카오 로그인으로 새 토큰을 받아
Settings → Secrets and variables → Actions → `KAKAO_REFRESH_TOKEN` 값을 바꿔 주세요.
