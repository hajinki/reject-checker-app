"""패스파인더 단어 원본(pathfinder_raw.txt, 노션 목록 그대로)을 pathfinder_terms.csv로 바꾼다.

  python build_pathfinder_csv.py

사용 / 확인 / 제외 중 하나로 처음 분류해 준다(규칙 기반 1차 분류, 사람이 검토해야 함).
  사용: 바꿀 단어로 쓸 수 있다
  확인: 쓸 수는 있지만 금리·한도·정부 지원금처럼 사람이 한 번 더 봐야 한다(기본값으로 적용 체크가 꺼진다)
  제외: 바꿀 단어로 쓰지 않는다(불법·사기 연상, 후기·커뮤니티, 타사 로그인, 비공식 기관명 등)
주의: 다시 실행하면 CSV를 새로 만든다. 손으로 고친 뒤에는 이 파일을 다시 돌리지 말고 CSV를 직접 고치세요.
"""
import csv
import os
import re
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
RAW, OUT = os.path.join(HERE, "pathfinder_raw.txt"), os.path.join(HERE, "pathfinder_terms.csv")

# (상태, 이유, 정규식) 위에서부터 먼저 맞는 규칙이 적용된다
RULES = [
    ("제외", "주소 조각·문장 조각·기호가 섞인 검색어(본문에 넣기 어려움)", r"ols semas|\bkr\b|발급 후$|=|\b1$|정책자금의 모든것"),
    ("제외", "불법·사기를 연상시키는 검색어(심의 위험)", r"대리대출|브로커|사기|불법|먹튀|스팸"),
    ("제외", "후기·커뮤니티 검색어", r"디시|후기|카페|나무위키|안대장"),
    ("제외", "타사 브랜드·로그인 검색어", r"하나은행|신한은행|우리은행|국민은행|신한카드|하나캐피탈|^kb |기업 ?뱅킹|인증서|인증센터|고객센터|아이디|로그인|전담직원|개인뱅킹|외담대|외매채|전자채권"),
    ("제외", "부적합 대상·P2P 검색어", r"p2p|신용불량|무직자|대학생|10등급"),
    ("제외", "금액·연도가 들어 있어 사실 확인이 필요한 검색어", r"\d+ ?만원|^0\d\d|\b2027\b|\b2026\b|\d{3}년"),
    ("제외", "비공식·옛 기관명 또는 사칭 위험이 있는 기관명", r"소상공인 ?진흥 ?공단|소상공인 진흥원|소상공인 공단|중소기업진흥공단|중소기업진흥센터|한국정책자금|한국 정책자금|한국중소기업|중소벤처정책자금센터|정책자금 ?지원센터|정책자금 ?상담센터|중소기업 ?지원 ?센터|중소기업지원센터|중소기업 비즈니스센터|기업공감원스톱|유한 회사|정책자금 24|중소 벤처기업진흥공단 중진공"),
    ("제외", "주제와 무관하거나 잡음인 검색어", r"다트|채용|연봉|이사장|상권|추경|강한 분석|정책 지도사|반도체|^ai |부동산|한자|영어|언어|게임|api|가이던스|가격|양식|^css|이지대환|희망대출|희망리턴|^bis |레버리지|전화$|전화번호|프랜차이즈|학원|교습소|요식업|가맹점"),
    ("확인", "영어 약어·용어: 정의가 달라질 수 있어 사람이 확인", r"^(capex|fcf|ebitda|nwc|icr|opex|coverage|expenditures|working|net working)\b"),
    ("확인", "금리·한도·조건·자격은 심의에서 민감한 표현", r"금리|한도|조건|자격|혜택|수수료|무이자"),
    ("확인", "정부 지원금 표현: 은행 상품과 헷갈리지 않게 뜻을 바꾸지 말 것", r"지원금|특별지원금|정부지원금|환급|정책지원금|지급일"),
    ("확인", "컨설팅 표현: 광고·권유로 읽힐 수 있음", r"컨설팅"),
    ("확인", "공식 명칭의 띄어쓰기·약칭 변형: 공식 표기는 소상공인시장진흥공단, 중소벤처기업진흥공단", r"소상공인 시장진흥공단|중진공|소진공"),
]

SEEDS = {  # 같은 뜻의 다른 표현(기본 제안, 팀 검토 필요). 더 넣으려면 여기나 CSV에 직접 추가
    "소상공인 정책자금 신청 방법": "소상공인 정책자금 신청 절차|소상공인 정책자금 신청하는 방법|소상공인 정책자금 신청 방식",
    "정책자금 신청 방법": "정책자금 신청 절차|정책자금 신청하는 방법",
    "중진공 정책자금 신청 방법": "중진공 정책자금 신청 절차",
    "소상공인 정책자금 지원대상": "소상공인 정책자금 지원 대상|소상공인 정책자금 지원 자격",
    "소상공인 정책자금 지원대상 확인서": "소상공인 정책자금 지원 대상 확인서",
    "소상공인 정책자금 신청 기간": "소상공인 정책자금 접수 기간|소상공인 정책자금 신청 일정",
    "소상공인 정책자금 신청서류": "소상공인 정책자금 신청 서류|소상공인 정책자금 제출 서류",
    "소상공인 정책자금 홈페이지": "소상공인 정책자금 공식 사이트|소상공인 정책자금 웹사이트",
    "매출채권 팩토링이란": "매출채권 팩토링의 의미|매출채권 팩토링의 정의",
    "팩토링 뜻": "팩토링의 의미",
    "운전자금 뜻": "운전자금의 의미|운전자금이란",
    "자본적 지출 뜻": "자본적 지출의 의미",
    "부채비율 공식": "부채비율 산식|부채비율 계산식",
    "소상공인 경영안정자금 신청": "소상공인 경영안정자금 신청 방법",
}


def classify(term):
    for status, why, pat in RULES:
        if re.search(pat, term, re.I):
            return status, why
    return "사용", ""


def main():
    cats, cur = OrderedDict(), None
    for ln in open(RAW, encoding="utf-8"):
        ln = ln.rstrip("\n")
        m = re.match(r"^- (.+?)\s*\((\d+)건?\)\s*$", ln)
        if m:
            cur = m.group(1)
            cats[cur] = []
            continue
        m = re.match(r"^\s{4}- (.+)$", ln)
        if m and cur:
            cats[cur].append(m.group(1).strip())
    terms = OrderedDict()
    for c, items in cats.items():
        for t in items:
            terms.setdefault(t, []).append(c)
    rows = []
    for t, cl in terms.items():
        status, why = classify(t)
        rows.append({"term": t, "status": status, "clusters": ";".join(cl), "hits": len(cl), "aliases": SEEDS.get(t, ""), "note": why})
    rows.sort(key=lambda r: ({"사용": 0, "확인": 1, "제외": 2}[r["status"]], -r["hits"], r["term"]))
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["term", "status", "clusters", "hits", "aliases", "note"])
        w.writeheader()
        w.writerows(rows)
    from collections import Counter
    print("고유 단어", len(rows), "|", dict(Counter(r["status"] for r in rows)), "| 별칭 입력된 단어", sum(1 for r in rows if r["aliases"]))
    print("분류별 단어 수:", {c: len(v) for c, v in cats.items()})
    return rows


if __name__ == "__main__":
    main()
