import json, math, re
from collections import Counter
import numpy as np, streamlit as st
from utils import generate, split_sentences, embed
from auth_gate import require_password, allow_call
from pathfinder import render_pathfinder_panel

st.set_page_config(page_title="콘텐츠 반려 위험 셀프 점검", page_icon="🔎")   # 반드시 첫 st 호출
require_password()   # 비밀번호(배포용). 로컬에서는 .streamlit/secrets.toml의 APP_PASSWORD로 통과

@st.cache_resource
def load_index():
    return np.load("data/vecs.npy"), json.load(open("data/meta.json", encoding="utf-8"))

vecs, meta = load_index()
BANNED = ["최저", "최고", "보장", "무조건", "확정", "100%", "업계 1위"]  # 규칙 필터


# ------------------------------------------------------------------ AI 점검 (Gemini 사용)
def retrieve(sentences, k=3):
    q = embed(sentences, "RETRIEVAL_QUERY")
    sims = q @ vecs.T
    out = []
    for i, s in enumerate(sentences):
        order = np.argsort(-sims[i])
        pick = lambda label: [
            {"text": meta[j]["text"], "case_id": meta[j]["case_id"],
             "reason": meta[j]["reason"], "sim": round(float(sims[i][j]), 2)}
            for j in order if meta[j]["label"] == label][:k]
        out.append({"sentence": s,
                    "rule_hits": [w for w in BANNED if w in s],
                    "similar_rejected": pick("rejected"),
                    "similar_passed": pick("passed")})
    return out

PROMPT = """너는 은행 콘텐츠 발행 전 셀프 점검 보조 도구다.
각 문장마다 비슷한 과거 반려 문장과 통과 문장, 규칙 필터 적중 결과가 주어진다.
- 반려 사례와 통과 사례를 비교해서, 반려 쪽에 더 가까운 문장만 지적하라.
- 통과 사례와 비슷하거나 근거가 약하면 지적하지 마라.
- 반려 사유는 추정치이므로 '유사 사례 기반 추정'으로 표현하고 단정하지 마라.
- 지적할 때는 근거가 된 case_id를 반드시 달고, 수정 제안을 써라.
형식: {"findings":[{"sentence","risk_level","matched_case_id","suspected_reason","suggestion"}]}

"""


# ------------------------------------------------------------------ 무료 점검 (AI 없이, 글자 유사도 + 규칙)
_ng = lambda s: Counter(re.sub(r"\s+", "", s)[i:i + n] for n in (2, 3) for i in range(len(re.sub(r"\s+", "", s)) - n + 1))

@st.cache_resource
def build_offline_index():
    docs = [_ng(m["text"]) for m in meta]
    df = Counter(g for d in docs for g in d)
    n = len(docs)
    idf = {g: math.log((n + 1) / (c + 1)) + 1 for g, c in df.items()}
    def vec(c):
        v = {g: t * idf.get(g, math.log(n + 1) + 1) for g, t in c.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {g: x / norm for g, x in v.items()}
    return [vec(d) for d in docs], vec

def retrieve_offline(sentences, k=3):
    dvecs, vec = build_offline_index()
    out = []
    for s in sentences:
        qv = vec(_ng(s))
        sims = [sum(w * d.get(g, 0.0) for g, w in qv.items()) for d in dvecs]
        order = sorted(range(len(sims)), key=lambda j: -sims[j])
        pick = lambda label: [
            {"text": meta[j]["text"], "case_id": meta[j]["case_id"], "reason": meta[j]["reason"], "sim": round(float(sims[j]), 2)}
            for j in order if meta[j]["label"] == label][:k]
        out.append({"sentence": s, "rule_hits": [w for w in BANNED if w in s],
                    "similar_rejected": pick("rejected"), "similar_passed": pick("passed")})
    return out

def judge_offline(evidence, thr=0.40, margin=0.05):
    """AI 없이 판정: 규칙 필터에 걸리거나, 반려 사례와의 유사도가 통과 사례보다 확실히 높은 문장만 지적한다."""
    findings = []
    for e in evidence:
        rej = e["similar_rejected"][0] if e["similar_rejected"] else None
        ok = e["similar_passed"][0] if e["similar_passed"] else None
        if e["rule_hits"]:
            findings.append({"sentence": e["sentence"], "risk_level": "높음",
                             "matched_case_id": rej["case_id"] if rej else "-",
                             "suspected_reason": "규칙 필터 적중: " + ", ".join(e["rule_hits"]),
                             "suggestion": "해당 표현을 빼거나, 근거·조건·기준일을 함께 표시하세요." + (f" 비슷한 통과 문장: {ok['text']}" if ok and ok["sim"] >= 0.2 else "")})
        elif rej and rej["sim"] >= thr and (not ok or rej["sim"] >= ok["sim"] + margin):
            findings.append({"sentence": e["sentence"], "risk_level": "중간",
                             "matched_case_id": rej["case_id"],
                             "suspected_reason": f"유사 반려 사례 기반 추정: {rej['reason']} (글자 유사도 {rej['sim']})",
                             "suggestion": "유사 반려 문장과 어떻게 다른지 확인하고 표현을 조정하세요." + (f" 비슷한 통과 문장: {ok['text']}" if ok and ok["sim"] >= 0.2 else "")})
    return findings


def _is_quota_error(e):
    t = str(e)
    return "RESOURCE_EXHAUSTED" in t or "429" in t or "spending cap" in t


def limited_generate(prompt):
    """패스파인더 AI 제안용. 한 접속당 호출 횟수를 센다(지출 한도 보호)."""
    if not allow_call():
        raise RuntimeError("호출 횟수 초과")
    return generate(prompt)

def show(findings, mode):
    if not findings:
        st.success("과거 반려 패턴과 유사한 표현이 발견되지 않았습니다.")
    for x in findings:
        st.error(f"**{x['sentence']}**  ·  위험도 {x['risk_level']}\n\n"
                 f"추정 사유: {x['suspected_reason']} (유사 사례 #{x['matched_case_id']})\n\n💡 {x['suggestion']}")
    st.caption("과거 사례 기반 사전 점검 보조 결과이며, 실제 심의 결과를 보장하지 않습니다." + (" · 무료 모드(AI 없이 글자 유사도와 규칙으로 점검)" if mode == "free" else ""))

def run_check(text):
    """반려 위험 점검. 처음 점검과 '치환한 글로 다시 점검'이 같은 함수를 쓴다.
    AI(Gemini)를 쓰다가 한도·서버 오류가 나면 자동으로 무료 모드로 바꿔 계속한다."""
    sentences = split_sentences(text)
    if not st.session_state.get("free_mode"):
        if allow_call():
            try:
                with st.spinner("유사 사례 검색 중..."):
                    evidence = retrieve(sentences)
                with st.spinner("AI 판정 중... (서버가 혼잡하면 최대 1~2분 걸릴 수 있어요)"):
                    raw = generate(PROMPT + json.dumps(evidence, ensure_ascii=False))
                return show(json.loads(raw)["findings"], "ai")
            except Exception as e:
                if _is_quota_error(e):
                    st.warning("AI 사용 한도를 다 써서 **무료 모드**(AI 없이 글자 유사도와 규칙)로 점검했어요.")
                else:
                    st.warning("AI 서버가 혼잡해서 **무료 모드**로 점검했어요. AI 판정이 필요하면 잠시 후 다시 눌러주세요.")
                st.caption(str(e)[:120])
        else:
            return
    with st.spinner("무료 모드로 점검 중..."):
        show(judge_offline(retrieve_offline(sentences)), "free")


st.title("콘텐츠 반려 위험 셀프 점검")
st.sidebar.checkbox("AI 없이 점검 (무료 모드)", value=True, key="free_mode",
                    help="Gemini를 쓰지 않고 글자 유사도와 규칙 필터로 점검합니다. AI 한도가 없을 때 사용하세요.")
text = st.text_area("검토할 콘텐츠", height=200)

if st.button("점검") and text:
    run_check(text)

if text.strip():
    # 패스파인더 단어로 바꿀 수 있는 표현을 제안한다. 바꾼 글은 위의 반려 점검을 다시 돌릴 수 있다.
    # 별칭 치환·띄어쓰기 맞춤은 AI 없이 동작하고, AI 제안만 Gemini를 쓴다(무료 모드에서는 끔).
    render_pathfinder_panel(st, text, generate=None if st.session_state.get("free_mode") else limited_generate,
                            recheck=run_check, banned=BANNED)
