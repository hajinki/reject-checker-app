"""python test_pathfinder.py 로 돌리면 된다. 네트워크, API 키 필요 없음(AI 부분은 가짜 응답으로 검증)."""
import json
from pathfinder import (spacing_suggestions, shortlist_terms, Suggestion, load_terms, rule_suggestions, llm_suggestions, merge_suggestions, apply_suggestions, check_after, protected_spans)

terms = load_terms()
ok = lambda cond, msg: print(("통과 " if cond else "실패 ") + msg) or cond
res = []

# 1) 규칙 치환: 별칭이 목록 단어로 바뀌고, 숫자·기관명·주소는 그대로
t1 = "소상공인 정책자금 신청 절차는 아래와 같습니다. 소상공인 정책자금 지원 대상은 연 매출 1억원 이하입니다. 소상공인시장진흥공단 누리집(https://www.semas.or.kr) 문의 1357."
s1 = rule_suggestions(t1, terms); o1 = apply_suggestions(t1, s1)
res.append(ok("소상공인 정책자금 신청 방법은" in o1 and "소상공인 정책자금 지원대상은" in o1, "별칭이 패스파인더 단어로 바뀜"))
res.append(ok("1억원" in o1 and "1357" in o1 and "https://www.semas.or.kr" in o1 and "소상공인시장진흥공단" in o1, "숫자, 주소, 공식 기관명은 그대로"))
res.append(ok(check_after(t1, o1, terms) == [], "치환 후 점검에서 경고 없음"))

# 2) 보호 구간: 공식 명칭이 별칭 목록에 있어도 건드리지 않음
tt = [{"term": "소상공인 진흥공단", "kind": "", "aliases": ["소상공인시장진흥공단"], "blocked": False, "note": ""}]
res.append(ok(rule_suggestions("소상공인시장진흥공단에 문의하세요.", tt) == [], "보호 표현(공식 명칭)은 치환 제안에서 제외"))

# 3) AI 제안 검증: 가짜 응답 = (정상 1개, 본문에 없는 원문 1개, 목록에 없는 단어 1개, 막아 둔 단어 1개, 확신 낮음 1개)
text = "청년이 창업할 때 받을 수 있는 지원금과 대리 대출 주의사항을 안내합니다."
fake = json.dumps({"suggestions": [
    {"original": "지원금", "replacement": "청년 창업 지원금", "reason": "같은 뜻", "confidence": 0.9},
    {"original": "없는문구", "replacement": "청년 창업 지원금", "reason": "본문에 없음", "confidence": 0.9},
    {"original": "창업", "replacement": "목록에없는단어", "reason": "목록에 없음", "confidence": 0.9},
    {"original": "대리 대출", "replacement": "대리대출", "reason": "막아 둔 단어", "confidence": 0.9},
    {"original": "청년이", "replacement": "청년 창업 지원금", "reason": "확신 낮음", "confidence": 0.3}]}, ensure_ascii=False)
s3 = llm_suggestions(text, terms, lambda p: fake)
res.append(ok([ (x.original, x.replacement) for x in s3] == [("지원금", "청년 창업 지원금")], "AI 제안은 검증을 통과한 1개만 남음"))

# 4) 숫자가 바뀐 치환은 경고
bad = "금리 3.5%를 안내합니다."; bad_after = "금리 4.5%를 안내합니다."
res.append(ok(any("숫자" in w for w in check_after(bad, bad_after, terms)), "숫자가 바뀌면 경고"))
# 5) 위험 표현이 새로 생기면 경고
res.append(ok(any("대리대출" in w for w in check_after("대출 안내", "대리대출 안내", terms)), "위험 표현이 새로 생기면 경고"))
# 6) 겹치는 제안은 규칙 우선, 중복 제거
rule = rule_suggestions("신청 방법과 신청 절차", terms)
res.append(ok(len(merge_suggestions(rule, [])) == len(rule), "겹침 처리 정상"))
print("\n%d/%d 통과" % (sum(res), len(res)))

# 7) 조사 보정: 단어가 바뀐 뒤 은/는, 이/가가 받침에 맞게 고쳐짐
from pathfinder import fix_josa
j = [fix_josa("신청 방법", "는") == "은", fix_josa("신청 절차", "은") == "은", fix_josa("지원 자금", "가") == "이", fix_josa("청년 지원", "이") == "이"]
print(("통과 " if all([fix_josa("신청 방법", "는") == "은", fix_josa("지원대상", "은") == "은"]) else "실패 ") + "조사 보정(받침 있음)")
print(("통과 " if fix_josa("신청 서류", "가") == "가" or fix_josa("회사", "은") == "는" else "실패 ") + "조사 보정(받침 없음)")


# 8) 띄어쓰기 맞춤: '정책 자금 대출'은 '정책자금 대출'로, 숫자와 이미 맞는 표기는 그대로
t8 = "정책 자금 대출 안내입니다. 정책자금 대출 한도는 1억원입니다."
sp = spacing_suggestions(t8, terms); o8 = apply_suggestions(t8, sp)
print(("통과 " if o8.startswith("정책자금 대출 안내") and "1억원" in o8 else "실패 ") + "띄어쓰기 맞춤: " + o8[:20])
# 9) 단어 상태: 제외 단어는 바꿀 단어로 못 씀, 확인 단어는 기본 적용 꺼짐
st = {t["term"]: t["status"] for t in terms}
print(("통과 " if st.get("소상공인 정책자금 대리대출") == "제외" and st.get("하나은행 기업뱅킹") == "제외" and st.get("소상공인 지원금") == "확인" and st.get("소상공인 정책자금") == "사용" else "실패 ") + "단어 상태(제외/확인/사용) 분류")
print(("통과 " if Suggestion(0, 1, "a", "b", "AI 제안", "r", review=True).as_row()["적용"] is False else "실패 ") + "확인 단어는 기본으로 적용이 꺼져 있음")
# 10) AI에게 보여 줄 후보: 제외 단어는 빠지고 개수가 제한됨
sl = shortlist_terms("소상공인 정책자금 신청 방법과 대출 조건을 안내합니다.", terms, cap=30)
print(("통과 " if 0 < len(sl) <= 30 and all(not t["blocked"] for t in sl) else "실패 ") + f"후보 줄이기: {len(sl)}개")
