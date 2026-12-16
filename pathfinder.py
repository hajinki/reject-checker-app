"""패스파인더 단어 치환 제안 모듈 (reject-checker용)

콘텐츠를 넣으면, 우리가 패스파인더에서 찾은 단어(pathfinder_terms.csv)로 바꿀 수 있는 표현을 찾아
"제안"으로 보여 준다. 자동으로 고치지 않고, 사람이 적용 여부를 고른다.

세 가지 방식으로 후보를 찾는다.
  1) 규칙: CSV의 aliases(같은 뜻의 다른 표현)가 본문에 있으면 제안. 결과가 항상 같고 근거가 분명하다.
  2) 띄어쓰기: 본문에 '정책 자금 대출'처럼 쓴 표현을 패스파인더 표기('정책자금 대출')로 맞춘다. 뜻이 같아서 가장 안전하다.
  3) AI:   Gemini가 "의미가 같은 표현"을 찾아 제안. 목록에 있는 단어로만, 본문에 있는 문자열 그대로만 받아들인다.

단어 상태: 사용(바꿀 단어로 쓸 수 있음) / 확인(금리·한도·정부 지원금 등, 사람이 확인, 기본 적용 꺼짐) / 제외(쓰지 않음).

안전장치(심의 도구라서 중요하다)
  - 숫자, 금액, 금리, 기관명, 상품명, 법적 고지 문구는 건드리지 않는다(protected_terms.txt + 숫자 패턴).
  - blocked=1인 단어(예: 대리대출)는 바꿀 단어로 쓰지 않는다.
  - 치환 후 숫자가 달라졌거나 위험 표현이 새로 생기면 경고한다.
  - 치환한 글은 반려 점검을 다시 돌리도록 hook(recheck)을 받는다.
"""
import csv
import difflib
import html
import io
import json
import os
import re
from dataclasses import dataclass, asdict

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TERMS = os.path.join(HERE, "pathfinder_terms.csv")
DEFAULT_PROTECTED = os.path.join(HERE, "protected_terms.txt")

# 치환 결과에 새로 생기면 경고할 표현(심의에서 자주 문제 되는 말). 필요하면 늘리세요.
RISKY_WORDS = ["대리대출", "무심사", "100% 승인", "100%승인", "누구나 가능", "무조건", "최저금리", "무서류", "당일 입금 보장"]

PROTECT_PATTERNS = [
    r"https?://\S+",
    r"[\w.\-]+@[\w.\-]+\.\w+",
    r"\d{2,4}-\d{3,4}-\d{4}",
    r"\d[\d,\.]*\s*(?:%|퍼센트|원|만원|억원|억|조원|개월|년|월|일|배|건|명|회|세|P|p)?",
    r"준법감시인[^\n]{0,40}",
    r"제\s?\d{2,4}-\d+호",
]


@dataclass
class Suggestion:
    start: int
    end: int
    original: str
    replacement: str
    kind: str          # "별칭 치환" 또는 "AI 제안"
    reason: str
    confidence: float = 1.0
    review: bool = False   # True면 사람이 꼭 확인해야 하는 단어(기본 적용 꺼짐)
    cluster: str = ""      # 패스파인더 분류(예: 정책자금 신청)

    def as_row(self):
        return {"적용": not self.review, "원문": self.original, "바꿀 단어": self.replacement, "종류": self.kind,
                "분류": self.cluster, "이유": ("⚠ 확인 필요 · " if self.review else "") + self.reason, "위치": self.start}


# ------------------------------------------------------------------ 단어 목록 읽기
def load_terms(source=None):
    """CSV 경로, 업로드 파일(file-like), 또는 CSV 문자열을 읽는다. 열: term, kind, aliases, blocked, note"""
    if source is None:
        source = DEFAULT_TERMS
    if isinstance(source, (str, os.PathLike)) and os.path.exists(str(source)):
        raw = open(source, encoding="utf-8-sig").read()
    elif hasattr(source, "read"):
        data = source.read()
        raw = data.decode("utf-8-sig") if isinstance(data, bytes) else data
    else:
        raw = str(source)
    terms, seen = [], set()
    for row in csv.DictReader(io.StringIO(raw)):
        term = (row.get("term") or "").strip()
        if not term or term in seen:
            continue
        seen.add(term)
        status = (row.get("status") or "").strip()
        if not status:   # 예전 형식(blocked 열)과도 호환
            status = "제외" if str(row.get("blocked") or "0").strip() in ("1", "true", "True", "Y", "y") else "사용"
        aliases = [a.strip() for a in (row.get("aliases") or "").split("|") if a.strip()]
        clusters = [c.strip() for c in (row.get("clusters") or row.get("kind") or "").split(";") if c.strip()]
        try:
            hits = int(row.get("hits") or len(clusters) or 1)
        except ValueError:
            hits = 1
        terms.append({"term": term, "status": status, "blocked": status == "제외", "review": status == "확인",
                      "clusters": clusters, "hits": hits, "aliases": aliases, "kind": (row.get("kind") or "").strip(),
                      "note": (row.get("note") or "").strip()})
    return terms


def load_protected(path=None):
    path = path or DEFAULT_PROTECTED
    if not os.path.exists(path):
        return []
    return [ln.strip() for ln in open(path, encoding="utf-8") if ln.strip() and not ln.lstrip().startswith("#")]


# ------------------------------------------------------------------ 보호 구간
def protected_spans(text, protected_terms=None):
    spans = []
    for pat in PROTECT_PATTERNS:
        for m in re.finditer(pat, text):
            if m.end() > m.start():
                spans.append((m.start(), m.end()))
    for t in (protected_terms if protected_terms is not None else load_protected()):
        for m in re.finditer(re.escape(t), text):
            spans.append((m.start(), m.end()))
    spans.sort()
    merged = []
    for s, e in spans:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def _overlaps(a, b):
    return a[0] < b[1] and b[0] < a[1]


def _hits_protected(span, prot):
    return any(_overlaps(span, p) for p in prot)


# ------------------------------------------------------------------ 1) 규칙 기반
def _alias_regex(alias):
    parts = alias.split()
    body = r"\s*".join(re.escape(p) for p in parts) if len(parts) > 1 else re.escape(alias)
    return re.compile(r"(?<![가-힣A-Za-z0-9])" + body)


def rule_suggestions(text, terms, protected_terms=None):
    prot = protected_spans(text, protected_terms)
    found = []
    for t in terms:
        if t["blocked"]:
            continue
        for alias in t["aliases"]:
            for m in _alias_regex(alias).finditer(text):
                span = (m.start(), m.end())
                if text[span[0]:span[1]] == t["term"] or _hits_protected(span, prot):
                    continue
                found.append(Suggestion(span[0], span[1], text[span[0]:span[1]], t["term"], "별칭 치환",
                                        f"'{alias}'은(는) 패스파인더 단어 '{t['term']}'와 같은 뜻으로 등록됨",
                                        review=t.get("review", False), cluster=(t.get("clusters") or [""])[0]))
    return _resolve_overlaps(found)



# ------------------------------------------------------------------ 1-2) 띄어쓰기 맞춤
def _loose_regex(term):
    chars = [re.escape(ch) for ch in term if not ch.isspace()]
    return re.compile(r"(?<![가-힣A-Za-z0-9])" + r"\s{0,2}".join(chars))


def spacing_suggestions(text, terms, protected_terms=None, min_len=4):
    """본문에 '정책 자금 대출'처럼 띄어쓴 표현을 패스파인더 표기('정책자금 대출')로 맞춘다. 뜻이 같아 가장 안전한 치환이다."""
    prot = protected_spans(text, protected_terms)
    found = []
    for t in terms:
        term = t["term"]
        if t["blocked"] or len(term.replace(" ", "")) < min_len or not re.search(r"[가-힣]", term):
            continue
        for m in _loose_regex(term).finditer(text):
            span = (m.start(), m.end())
            seg = text[span[0]:span[1]]
            if seg == term or "\n" in seg or len(seg) > len(term) + 4 or _hits_protected(span, prot):
                continue
            found.append(Suggestion(span[0], span[1], seg, term, "띄어쓰기 맞춤", "띄어쓰기를 패스파인더 표기와 맞춤(뜻 변화 없음)",
                                    review=t.get("review", False), cluster=(t.get("clusters") or [""])[0]))
    return _resolve_overlaps(found)


def shortlist_terms(text, terms, cap=120):
    """AI에게 보여 줄 단어를 본문과 글자가 겹치는 순서로 줄인다(목록이 수백 개라 모두 넣으면 엉뚱한 제안이 늘어난다)."""
    grams = lambda s: {s[i:i + 2] for i in range(len(s) - 1)}
    tg = grams(re.sub(r"\s+", "", text))
    scored = []
    for t in terms:
        if t["blocked"]:
            continue
        g = grams(t["term"].replace(" ", ""))
        scored.append((len(g & tg) / max(1, len(g)), t["hits"], t))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    return [t for sc, _, t in scored[:cap] if sc > 0]


# ------------------------------------------------------------------ 2) AI 제안
LLM_PROMPT = """너는 은행 콘텐츠 교정 보조자다. [콘텐츠]에서 의미를 조금도 바꾸지 않고 [패스파인더 단어 목록]의 단어로 바꿔 쓸 수 있는 표현만 찾아라.
규칙:
1. original은 콘텐츠에 있는 문자열을 그대로 복사한다(띄어쓰기 포함, 한 글자도 바꾸지 마라).
2. replacement는 목록에 있는 단어를 그대로 쓴다. 목록에 없는 말은 만들지 마라.
3. 숫자, 금액, 금리, 기간, 조건, 기관명, 상품명, 법적 고지 문구는 바꾸지 마라.
4. 의미가 조금이라도 달라지거나 확실하지 않으면 제안하지 마라. 제안이 없으면 빈 목록을 낸다.
5. 서로 겹치지 않게, 최대 {max_n}개.
JSON만 출력한다: {{"suggestions":[{{"original":"...","replacement":"...","reason":"...","confidence":0.0}}]}}
"""


def _parse_json(text):
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    try:
        return json.loads(t)
    except Exception:
        m = re.search(r"\{.*\}", t, re.S)
        return json.loads(m.group(0)) if m else {"suggestions": []}


def llm_suggestions(text, terms, generate, protected_terms=None, max_n=12, min_conf=0.6):
    """generate(prompt)->문자열(JSON). utils.generate를 그대로 넘기면 된다. 검증을 통과한 제안만 돌려준다."""
    allowed = {t["term"]: t for t in terms if not t["blocked"]}
    if not allowed or not text.strip():
        return []
    shown = shortlist_terms(text, terms) or list(allowed.values())[:120]
    prompt = (LLM_PROMPT.format(max_n=max_n) + "\n[패스파인더 단어 목록]\n" + "\n".join(sorted(t["term"] for t in shown))
              + "\n\n[콘텐츠]\n" + text)
    try:
        data = _parse_json(generate(prompt))
    except Exception:
        return []
    prot = protected_spans(text, protected_terms)
    out = []
    for s in (data.get("suggestions") or [])[:max_n * 2]:
        orig, rep = str(s.get("original", "")), str(s.get("replacement", ""))
        try:
            conf = float(s.get("confidence", 0))
        except Exception:
            conf = 0.0
        if not orig or orig == rep or rep not in allowed or conf < min_conf or len(orig) > 40:
            continue
        for m in re.finditer(re.escape(orig), text):
            span = (m.start(), m.end())
            if _hits_protected(span, prot):
                continue
            out.append(Suggestion(span[0], span[1], orig, rep, "AI 제안", str(s.get("reason", "의미가 같은 표현"))[:120], conf,
                                  review=True, cluster=(allowed[rep].get("clusters") or [""])[0]))
    return _resolve_overlaps(out)


# ------------------------------------------------------------------ 합치기와 적용
def _resolve_overlaps(items):
    items = sorted(items, key=lambda x: (-(x.end - x.start), x.start))
    kept = []
    for it in items:
        if not any(_overlaps((it.start, it.end), (k.start, k.end)) for k in kept):
            kept.append(it)
    return sorted(kept, key=lambda x: x.start)


def merge_suggestions(*lists):
    """앞에 준 목록을 우선하고, 겹치지 않는 제안만 뒤에서 더한다. (별칭 치환, 띄어쓰기, AI 제안 순서로 넘긴다)"""
    kept = []
    for items in lists:
        for it in items:
            if not any(_overlaps((it.start, it.end), (k.start, k.end)) for k in kept):
                kept.append(it)
    return sorted(kept, key=lambda x: x.start)



def _has_batchim(word):
    for ch in reversed(word.strip()):
        if "가" <= ch <= "힣":
            return (ord(ch) - 0xAC00) % 28 != 0
        if ch.isdigit():
            return ch in "013678"      # 일,영,삼,육,칠,팔 → 받침 있음 (이=2, 사=4, 오=5, 구=9 → 없음)
        if ch.isalpha():
            return False
    return False


_JOSA = [("은", "는"), ("이", "가"), ("을", "를"), ("과", "와")]


def fix_josa(word, following):
    """following(바꾼 단어 바로 뒤 글자들)의 조사를 word의 받침에 맞게 고쳐 돌려준다."""
    if not following:
        return following
    b = _has_batchim(word)
    for with_b, without_b in _JOSA:
        for cur in (with_b, without_b):
            if following.startswith(cur) and (len(following) == 1 or not ("가" <= following[1] <= "힣") or following[1] in "에서도만의"):
                want = with_b if b else without_b
                return want + following[1:]
    if following.startswith("으로") or following.startswith("로"):
        rest = following[2:] if following.startswith("으로") else following[1:]
        return ("으로" if b and not word.rstrip().endswith("ㄹ") else "로") + rest if (b is not None) else following
    return following


def apply_suggestions(text, accepted, fix_particles=True):
    out = text
    for it in sorted(accepted, key=lambda x: x.start, reverse=True):
        if out[it.start:it.end] != it.original:
            continue  # 본문이 바뀌어 위치가 어긋나면 건너뜀(안전)
        tail = out[it.end:it.end + 3]
        fixed = fix_josa(it.replacement, tail) if fix_particles else tail
        out = out[:it.start] + it.replacement + fixed + out[it.end + len(tail):]
    return out


# ------------------------------------------------------------------ 치환 후 점검
def check_after(before, after, terms=None, protected_terms=None, extra_risky=None):
    warns = []
    nums = lambda s: re.findall(r"\d[\d,\.]*", s)
    if nums(before) != nums(after):
        warns.append("숫자가 달라졌습니다. 금액·금리·기간·전화번호가 바뀌었는지 확인하세요.")
    for w in RISKY_WORDS + list(extra_risky or []) + [t["term"] for t in (terms or []) if t["blocked"] and not t["term"].startswith("소상공인 진흥")]:
        if w in after and w not in before:
            warns.append(f"치환 후 위험 표현 '{w}'이(가) 새로 생겼습니다.")
    for p in (protected_terms if protected_terms is not None else load_protected()):
        if before.count(p) != after.count(p):
            warns.append(f"보호 표현 '{p}'의 개수가 달라졌습니다.")
    return warns


def diff_html(before, after):
    a, b = before.split(" "), after.split(" ")
    sm = difflib.SequenceMatcher(None, a, b)
    parts = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            parts.append(html.escape(" ".join(a[i1:i2])))
        else:
            if i2 > i1:
                parts.append(f"<del style='background:#ffe3e3;color:#b42318'>{html.escape(' '.join(a[i1:i2]))}</del>")
            if j2 > j1:
                parts.append(f"<ins style='background:#dce8ff;color:#0b3a82;text-decoration:none;font-weight:700'>{html.escape(' '.join(b[j1:j2]))}</ins>")
    return "<div style='line-height:1.9;white-space:pre-wrap'>" + " ".join(parts) + "</div>"


# ------------------------------------------------------------------ Streamlit 화면 부품
def render_pathfinder_panel(st, text, generate=None, recheck=None, key="pf", banned=None):
    """app.py의 점검 결과 아래에 한 줄로 붙인다.  render_pathfinder_panel(st, text, generate=generate, recheck=my_recheck)
    generate: utils.generate (AI 제안용, 없으면 규칙만).  recheck(text): 치환한 글로 반려 점검을 다시 돌리는 함수(선택)."""
    import pandas as pd
    with st.expander("🔎 패스파인더 단어 치환 제안", expanded=False):
        up = st.file_uploader("패스파인더 단어 CSV (선택, 없으면 기본 목록 사용)", type="csv", key=key + "_up")
        terms = load_terms(up) if up else load_terms()
        st.caption(f"단어 {len(terms)}개 (사용 {sum(1 for t in terms if t['status'] == '사용')} · 확인 {sum(1 for t in terms if t['review'])} · 제외 {sum(1 for t in terms if t['blocked'])}). 제안만 하며, 적용은 직접 고릅니다. 확인 단어는 기본으로 체크가 꺼져 있습니다.")
        use_ai = st.checkbox("AI 제안도 받기 (의미가 같은 표현 찾기)", value=bool(generate), disabled=not generate, key=key + "_ai")
        if st.button("치환 제안 만들기", key=key + "_go"):
            rules = rule_suggestions(text, terms)
            spaced = spacing_suggestions(text, terms)
            ai = llm_suggestions(text, terms, generate) if (use_ai and generate) else []
            st.session_state[key + "_sug"] = [asdict(s) for s in merge_suggestions(rules, spaced, ai)]
            st.session_state[key + "_text"] = text
        sug = st.session_state.get(key + "_sug")
        if sug is None:
            return
        if st.session_state.get(key + "_text") != text:
            st.info("콘텐츠가 바뀌었습니다. '치환 제안 만들기'를 다시 눌러 주세요.")
            return
        if not sug:
            st.success("바꿀 수 있는 표현을 찾지 못했습니다.")
            return
        df = pd.DataFrame([Suggestion(**s).as_row() for s in sug])
        edited = st.data_editor(df, hide_index=True, key=key + "_ed", disabled=["원문", "바꿀 단어", "종류", "분류", "이유", "위치"])
        accepted = [Suggestion(**sug[i]) for i, ok in enumerate(edited["적용"].tolist()) if ok]
        result = apply_suggestions(text, accepted)
        st.markdown("**바뀐 부분 미리보기**")
        st.markdown(diff_html(text, result), unsafe_allow_html=True)
        for w in check_after(text, result, terms, extra_risky=banned):
            st.warning("⚠️ " + w)
        st.text_area("치환한 글 (복사해서 쓰세요)", result, height=200, key=key + "_out")
        st.download_button("치환한 글 내려받기", result, file_name="치환한_콘텐츠.txt", key=key + "_dl")
        if recheck and st.button("치환한 글로 반려 점검 다시 하기", key=key + "_re"):
            recheck(result)
        st.caption("※ AI 제안은 의미가 같은지 사람이 확인해야 합니다. 이 도구는 심의 통과를 보장하지 않습니다.")


if __name__ == "__main__":
    demo = ("소상공인 정책자금 신청 절차는 아래와 같습니다. 지원 대상은 연 매출 1억원 이하 소상공인입니다. "
            "자세한 내용은 소상공인시장진흥공단 누리집(https://www.semas.or.kr)에서 확인하세요. 문의 1357.")
    terms = load_terms()
    s = rule_suggestions(demo, terms)
    out = apply_suggestions(demo, s)
    print("원문:", demo)
    print("치환:", out)
    for x in s:
        print(" -", x.original, "->", x.replacement, "|", x.reason)
    print("점검:", check_after(demo, out, terms) or "경고 없음")
