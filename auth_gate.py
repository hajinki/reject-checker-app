"""배포한 앱을 아무나 못 쓰게 막고, 한 사람이 AI를 너무 많이 부르지 못하게 하는 장치.
app.py 맨 위(st.set_page_config 바로 아래)에 두 줄을 넣으세요.

    from auth_gate import require_password, allow_call
    require_password()

AI를 부르는 버튼 안에서는 이렇게 씁니다.

    if not allow_call():
        st.stop()
"""
import hmac
import streamlit as st


def require_password(secret_key="APP_PASSWORD"):
    """st.secrets['APP_PASSWORD']와 같은 비밀번호를 입력해야 앱이 열린다. 비밀번호가 설정되지 않으면 막는다(실수 방지)."""
    try:
        expected = st.secrets.get(secret_key, "")
    except Exception:       # 로컬에 secrets.toml이 없을 때
        expected = ""
    if not expected:
        st.error("APP_PASSWORD가 설정되지 않아 사용할 수 없습니다. (로컬: .streamlit/secrets.toml에 APP_PASSWORD = \"아무거나\" 를 적고, 서버: Secrets에 넣으세요)")
        st.stop()
    if st.session_state.get("_auth_ok"):
        return
    pw = st.text_input("비밀번호", type="password")
    if pw and hmac.compare_digest(pw.encode("utf-8"), expected.encode("utf-8")):   # 한글 비밀번호도 안전하게 비교
        st.session_state["_auth_ok"] = True
        st.rerun()
    elif pw:
        st.error("비밀번호가 맞지 않습니다.")
    st.stop()


def allow_call(limit=30):
    """한 접속(세션)에서 AI 호출 횟수를 센다. 넘으면 False. 월 지출 한도를 지키려는 안전장치."""
    n = st.session_state.get("_ai_calls", 0)
    if n >= limit:
        st.warning(f"이 접속에서 쓸 수 있는 점검 횟수({limit}회)를 다 썼습니다. 새로고침 후 다시 시도하거나 담당자에게 문의하세요.")
        return False
    st.session_state["_ai_calls"] = n + 1
    return True
