# 패스파인더 단어 치환 기능 + 깃허브 배포

## 1. 파일 넣기

이 폴더의 파일을 `D:\대외활동\reject-checker\` (app.py가 있는 곳)에 복사한다.

| 파일 | 역할 |
|---|---|
| `pathfinder.py` | 치환 제안 모듈(별칭 치환 + 띄어쓰기 맞춤 + AI 제안 + 안전장치 + 화면 부품) |
| `pathfinder_terms.csv` | 패스파인더 단어 418개와 상태(사용 / 확인 / 제외), 분류, 별칭 |
| `pathfinder_raw.txt` | 노션에서 받은 단어 목록 원본 (6개 분류) |
| `build_pathfinder_csv.py` | 원본을 CSV로 바꾸고 1차 분류하는 도구 (목록이 새로 오면 다시 돌린다) |
| `protected_terms.txt` | 치환하면 안 되는 표현(공식 기관명, 상품명, 심의 문구) |
| `test_pathfinder.py` | 시험 (`python test_pathfinder.py`, 15개) |
| `auth_gate.py` | 비밀번호와 호출 횟수 제한(배포할 때 필요) |

## 2. app.py에 끼우기 (두 줄)

```python
from pathfinder import render_pathfinder_panel      # 맨 위 import 근처

# 점검 결과를 다 보여 준 아래(콘텐츠를 담은 변수가 text일 때)
render_pathfinder_panel(st, text, generate=generate)
```

- `generate`는 `utils.py`의 `generate`를 그대로 쓴다(`from utils import generate`). AI 제안을 끄려면 `generate=None`.
- 치환한 글로 **반려 점검을 다시 돌리는 버튼**을 넣으려면 점검 로직을 함수로 묶어 `recheck=함수`로 넘긴다.
  (점검 버튼 안의 코드를 `def run_check(text): ...`로 옮기면 된다. app.py를 보여 주면 대신 정리해 준다.)

## 3. 단어 목록 관리

`pathfinder_terms.csv`의 열: `term`(단어), `status`(사용/확인/제외), `clusters`(패스파인더 분류), `hits`(몇 개 분류에 나왔는지), `aliases`(같은 뜻의 다른 표현), `note`(이유).

| 상태 | 뜻 | 화면에서 |
|---|---|---|
| **사용** | 바꿀 단어로 써도 된다 (185개) | 적용 체크가 켜진 채로 제안 |
| **확인** | 금리·한도·정부 지원금·영어 약어처럼 사람이 한 번 더 봐야 한다 (52개) | 제안하되 **체크가 꺼져 있고** "확인 필요"가 붙음 |
| **제외** | 바꿀 단어로 쓰지 않는다 (181개) | 절대 제안하지 않음 |

제외한 이유(1차 분류, 반드시 팀이 검토): 불법·사기 연상(대리대출, 브로커 등), 후기·커뮤니티(디시, 후기), 타사 브랜드·로그인(신한은행 기업뱅킹 등), P2P·부적합 대상, 금액·연도가 든 검색어, 비공식·옛 기관명(소상공인 진흥공단, 중소기업진흥공단 등), 주제와 무관한 잡음(다트, 채용, 연봉 등), 주소·문장 조각.

- `aliases`: 본문에 있으면 `term`으로 바꿀 **같은 뜻의 다른 표현**. 여러 개는 `|`로 잇는다. 지금은 14개 단어에 기본값이 들어 있다(팀 검토 필요).
- 별칭이 없어도 두 가지는 자동으로 동작한다: **띄어쓰기 맞춤**(정책 자금 대출 → 정책자금 대출), **AI 제안**(의미가 같은 표현 찾기).
- CSV는 엑셀에서 열어도 된다(저장할 때 CSV UTF-8). 새 목록이 오면 `pathfinder_raw.txt`를 바꾸고 `python build_pathfinder_csv.py`를 돌린다. **손으로 고친 뒤에는 이 도구를 다시 돌리지 말고** CSV를 직접 고친다(다시 만들면 수정이 사라진다).

## 4. 이 기능이 하는 일과 하지 않는 일

- 하는 일: 본문에서 바꿀 수 있는 표현을 **제안**하고, 바뀐 부분을 색으로 보여 주고, 적용 여부는 사람이 고른다.
- 지키는 것: 숫자, 금액, 금리, 전화번호, 주소(URL), 공식 기관명, 상품명, 심의 문구는 건드리지 않는다. 바꾼 뒤 조사(은/는 등)를 받침에 맞게 고친다.
- 경고하는 것: 치환 뒤 숫자가 달라졌거나 위험 표현(대리대출, 무심사 등)이 새로 생기면 경고한다.
- 하지 않는 일: 심의 통과를 보장하지 않는다. AI 제안은 뜻이 같은지 사람이 확인해야 한다.

## 5. 깃허브로 배포하기: 먼저 알아둘 것

- **GitHub Pages는 정적 파일만** 올릴 수 있어서 이 앱(Streamlit, 파이썬 서버)은 못 올린다. 대시보드는 정적이라 가능했던 것이다.
- 깃허브에 올려서 쓰는 방법은 **Streamlit Community Cloud**(share.streamlit.io)이다. 깃허브 저장소를 연결하면 앱 주소가 생긴다.
  요금과 비공개 저장소, 접근 제한 정책은 바뀔 수 있으니 가입 화면에서 확인한다.

### 올리기 전에 꼭 확인 (심의 도구라서 중요)

| 확인 | 이유 |
|---|---|
| `data/`의 반려·통과 사례 원문과 임베딩이 **은행 자료인가?** | 외부 서버에 올라가므로 **은행 허락 없이 올리지 않는다.** 허락이 없으면 공개 데모 저장소를 따로 만들어 **시연용 가짜 사례만** 넣는다 |
| `.env`, API 키가 저장소에 없는가 | 키는 깃허브에 절대 올리지 않는다. `git status`에 `.env`가 보이면 중단 |
| **지출 한도** | 누구나 쓰면 AI 호출 비용이 든다. 월 한도가 이미 한 번 막혔으니 비밀번호와 호출 횟수 제한(auth_gate.py)을 꼭 켠다 |
| 앱을 **비공개**로 두기 | 앱 설정에서 보는 사람을 지정한 이메일로 제한한다 |

### 배포 순서

1. **환경변수 이름 확인**: `utils.py`가 API 키를 읽는 이름(예: `GEMINI_API_KEY`)을 확인한다. 값은 보여 주지 말고 **이름만** 안다.
2. **키를 secrets로 읽게 하기**: `utils.py`의 키를 읽는 줄 위에 한 번만 넣는다.
   ```python
   import os
   try:
       import streamlit as st
       for k in ("GEMINI_API_KEY",):               # 실제 이름으로 바꾼다
           if k in st.secrets: os.environ.setdefault(k, st.secrets[k])
   except Exception:
       pass
   ```
3. **requirements.txt 점검**: `streamlit`, `pandas`, `numpy`와 Gemini 라이브러리, 사용하는 모든 패키지가 들어 있어야 한다. 서버는 이 파일만 보고 설치한다.
4. **app.py에 비밀번호 걸기**: `st.set_page_config(...)` 바로 아래에
   ```python
   from auth_gate import require_password
   require_password()
   ```
   AI를 부르는 버튼 안에서는 `if not allow_call(): st.stop()`.
5. **.gitignore 확인**: `.env`, `.venv/`, `.streamlit/secrets.toml`, `__pycache__/`가 들어 있어야 한다.
6. **푸시**
   ```powershell
   cd D:\대외활동\reject-checker
   git add pathfinder.py pathfinder_terms.csv pathfinder_raw.txt build_pathfinder_csv.py protected_terms.txt auth_gate.py test_pathfinder.py README_패스파인더_배포.md app.py utils.py requirements.txt
   git status
   git commit -m "add pathfinder term replacement"
   git push
   ```
   (`git status`에 `.env`가 보이면 멈춘다.)
7. **share.streamlit.io**에서 New app → 저장소 `hajinki/reject-checker`, 브랜치 `main`, 파일 `app.py` → **Advanced settings → Secrets**에 아래를 붙여 넣는다.
   ```toml
   GEMINI_API_KEY = "키 값"
   APP_PASSWORD = "정한 비밀번호"
   ```
8. 앱이 뜨면 시험한다: 비밀번호 화면 → 콘텐츠 넣기 → 점검 → 패스파인더 치환 제안 → 적용 → 바뀐 부분 표시.

### 막힐 때

| 증상 | 해결 |
|---|---|
| `ModuleNotFoundError` | requirements.txt에 그 패키지 추가 후 푸시 |
| API 키 오류 | Secrets의 이름이 utils.py가 읽는 이름과 같은지 확인 |
| 데이터 파일을 못 찾음 | `data/`가 저장소에 있는지, 경로가 상대 경로인지 확인 |
| 429 / spending cap | 지출 한도를 올리거나 호출 횟수 제한을 낮춘다 |
