# -*- coding: utf-8 -*-
"""새로 들어온 후보 중 안전하고 확실한 것만 승인.txt 에 자동으로 올립니다.

2026년 8~12월에 준이야 님이 직접 고르고 넘긴 242개 사건을 보고 만든 규칙입니다.

  올림   주목도 4 이상, 또는 3 이면서 자주 고르시던 주제(음원·패션·미담 …)
  보류   민감한 내용 · BTS 지민인지 제목만으로 확실하지 않은 것 → 검수 화면에서 직접
  넘김   나머지. 검수 화면에 그대로 남으니 원하면 직접 체크하면 됩니다

한 번 판단한 사건은 다시 판단하지 않습니다 (자동기록.json).
그래서 체크를 풀어 내린 기사가 저절로 되살아나지 않습니다.
Claude 를 부르지 않으므로 추가 비용이 없습니다.
"""

import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import 만들기

# ── 여기만 고치면 됩니다 ─────────────────────────────────────
자동승인_켜기 = True     # False 로 바꾸면 예전처럼 전부 직접 고릅니다
한번에_최대   = 4        # 한 번 수집할 때 자동으로 올리는 사건 수
                         # (직접 고르실 때 수집 한 번에 평균 3건쯤이었습니다)

HERE    = os.path.dirname(os.path.abspath(__file__))
기록파일 = os.path.join(HERE, "자동기록.json")
기록_보관일 = 90

# 주목도 3 은 이 주제일 때만 올립니다
고르던주제 = re.compile(
    r"스트림|스트리밍|플래티넘|차트|스포티파이|빌보드|앰버서더|앰배서더|디올|티파니|"
    r"화보|보그|헤어|룩|틱톡|컴백|콘서트|협업|피처링|기부|소원|소아암|생일|인터뷰|"
    r"음악|안무|패션")

# ★ 자동으로 올리지 않는 것들. 사실이어도 명예훼손이 될 수 있어 사람이 봐야 합니다.
#   한국어 제목·요약은 Claude 가 순하게 바꿔 쓸 수 있어 원문 제목도 함께 봅니다.
민감 = [
    ("재산 추정",  r"순자산|자산|재산|재정|net worth|patrimoni|fortun[ae]|kekayaan|Vermögen"),
    ("열애·사생활", r"열애|연애|결혼|연인|교제|이혼|루머|소문|불화|사생활|아파트|송다은|정연|"
                r"스타일리스트|타로|엘리베이터|디스패치|탈퇴|"
                r"\bdating|girlfriend|boyfriend|\bmarr(?:y|ied|iage)|wedding|rumou?r|dispatch|"
                r"pacar|menikah|pernikahan|namor|casamento|novi[ao]\b|熱愛|結婚|交際|恋人|噂"),
    ("논란·비판",  r"논란|논쟁|비판|비난|의혹|야유|반발|차별|립싱크|엇갈|불참|조롱|악플|무례|"
                r"controvers|scandal|backlash|criticis|criticiz|slammed|lip.?sync|"
                r"kritik|hujat|kontroversi|pol[eé]mica|cr[ií]tica|炎上|批判|物議|疑惑"),
    ("건강",      r"수술|입원|투병|부상|코로나|건강|우울|불안|체중|충수|병원|자살|자해|"
                r"surger|hospital|injur|illness|depress|anxiety|suicid|sakit|手術|入院|負傷"),
    ("사건·법적",  r"사기|사칭|고소|소송|경고|위협|테러|경찰|피해|체포|사망|마약|약물|저작권|"
                r"법적|안전|사건|범죄|폭행|성추행|예비군|예비역|예비훈련|"
                r"lawsuit|\bsued?\b|arrest|police|threat|\bdeath|\bdied|\bdrugs?\b|scam|fraud|"
                r"golpe|estafa|penipu|逮捕|詐欺|死亡|薬物"),
    ("정치",      r"대통령|국회|의원|정치|정부|president|presidente\b|politic"),
]
민감 = [(이름, re.compile(식, re.I)) for 이름, 식 in 민감]

# 원문 제목에 이 말이 있어야 BTS 지민이라고 확신합니다
BTS표시 = re.compile(r"(?<![a-z])bts(?![a-z])|bangtan|방탄|防弾|バンタン|บีทีเอส", re.I)
다른그룹 = re.compile(r"(?<![a-z])(?:aoa|izna|aespa|karina)(?![a-z])|에스파|카리나|이즈나|신지민|방지민|"
                   r"권민아|バン・ジミン|シン・ジミン|イズナ|カリナ|ชินจีมิน|ควอนมินอา", re.I)
# '8년 연속' · '8세 팬' · '15억' 처럼 사건을 콕 집는 숫자
숫자말 = re.compile(r"\d+(?:번째|주년|개월|년|세|살|억|만)")


def 보류이유(무리):
    """사람이 봐야 하는 이유. 없으면 빈 글자."""
    글 = " ".join(f'{a.get("한글제목", "")} {a.get("요약", "")} {a.get("제목", "")}' for a in 무리)
    for 이름, 식 in 민감:
        if 식.search(글):
            return 이름
    if 다른그룹.search(글):
        return "다른 그룹 언급"
    if not BTS표시.search(무리[0].get("제목", "")):
        return "원문 제목에 BTS 없음"
    return ""


def 겹치나(제목, 이미):
    """이미 올린 소식과 같은 내용인지. 묶기보다 넉넉하게 봅니다."""
    ㄱ, 수 = 만들기._낱말(제목), set(숫자말.findall(제목))
    for 다른 in 이미:
        ㄴ = 만들기._낱말(다른)
        if 만들기._닮음(ㄱ, ㄴ) >= 0.34:
            return True
        # 같은 숫자가 나오고 말도 조금 겹치면 같은 소식입니다
        if 수 & set(숫자말.findall(다른)) and len(ㄱ & ㄴ) >= 2:
            return True
    return False


def 제목(무리):
    return 무리[0].get("한글제목") or 무리[0].get("제목", "")


def 고르기(새무리들, 이미, 최대=None):
    """[(무리, 판정, 이유)] —— 판정은 올림 / 보류 / 넘김."""
    최대 = 한번에_최대 if 최대 is None else 최대
    결과, 올린수, 이미 = [], 0, list(이미)
    # 주목도 높은 것, 여러 매체가 다룬 것, 국내에 덜 나온 것부터
    새무리들 = sorted(새무리들, key=lambda m: (
        -int(m[0].get("주목도", 3)), -len(m), max(int(a.get("국내수", 0)) for a in m)))
    for 무리 in 새무리들:
        점수, 이름 = int(무리[0].get("주목도", 3)), 제목(무리)
        이유 = 보류이유(무리)
        if 이유:
            결과.append((무리, "보류", 이유))
        elif not (점수 >= 4 or (점수 == 3 and 고르던주제.search(이름))):
            결과.append((무리, "넘김", "기준에 못 미침"))
        elif 겹치나(이름, 이미):
            결과.append((무리, "넘김", "이미 올린 소식과 겹침"))
        elif 올린수 >= 최대:
            결과.append((무리, "넘김", f"한 번에 {최대}건까지"))
        else:
            결과.append((무리, "올림", f"주목도 {점수}"))
            이미.append(이름)
            올린수 += 1
    return 결과


def 기록읽기():
    if not os.path.isfile(기록파일):
        return None
    with open(기록파일, encoding="utf-8") as f:
        return json.load(f)


def 기록쓰기(기록):
    한계 = (datetime.now(timezone.utc) - timedelta(days=기록_보관일)).strftime("%Y-%m-%d")
    기록 = {i: v for i, v in 기록.items() if v["날짜"] >= 한계}
    with open(기록파일, "w", encoding="utf-8") as f:
        json.dump(기록, f, ensure_ascii=False, indent=1)


def 요약남기기(줄들):
    """깃허브 Actions 실행 화면에도 결과를 보여줍니다."""
    print("\n".join(줄들))
    곳 = os.environ.get("GITHUB_STEP_SUMMARY")
    if 곳:
        with open(곳, "a", encoding="utf-8") as f:
            f.write("\n".join(줄들) + "\n")


def main():
    if not 자동승인_켜기:
        print("  자동 승인이 꺼져 있습니다.")
        return 0
    자료 = 만들기.후보읽기()
    기사들, 수집 = 자료["기사"], 자료.get("마지막수집", {})
    오늘 = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    기록 = 기록읽기()
    if 기록 is None:
        # 처음 켤 때 이미 있던 후보는 사람이 본 것들입니다. 건드리지 않습니다.
        기록쓰기({a["id"]: {"판정": "시작전", "이유": "", "날짜": 오늘} for a in 기사들})
        print(f"  자동 승인을 시작합니다. 기존 후보 {len(기사들)}건은 그대로 둡니다.")
        return 0

    승인 = set(만들기.승인읽기())
    최신일 = 수집.get("날짜", "")
    무리들 = 만들기.사건묶기(기사들)
    이미 = [제목(m) for m in 무리들 if any(a["id"] in 승인 for a in m)]
    # 이번 수집에서 통째로 처음 들어온 사건만 봅니다
    새 = [m for m in 무리들
          if all(a.get("수집일") == 최신일 for a in m)
          and not any(a["id"] in 승인 or a["id"] in 기록 for a in m)]

    결과 = 고르기(새, 이미)
    if "네이버" in (수집.get("문제") or ""):
        # 국내 검색이 실패했으면 '국내 0건' 을 믿을 수 없습니다
        결과 = [(m, "보류", "국내 검색 오류") if p == "올림" else (m, p, y) for m, p, y in 결과]

    올림 = [m for m, p, _ in 결과 if p == "올림"]
    if 올림:
        with open(만들기.승인파일, encoding="utf-8") as f:
            글 = f.read()
        with open(만들기.승인파일, "w", encoding="utf-8") as f:
            f.write(글.rstrip("\n") + "\n"
                    + "".join(f'{m[0]["id"]}  {제목(m)[:60]}\n' for m in 올림))

    for m, p, y in 결과:
        for a in m:
            기록[a["id"]] = {"판정": p, "이유": y, "날짜": 오늘}
    기록쓰기(기록)

    셈 = {k: sum(1 for _, p, _ in 결과 if p == k) for k in ("올림", "보류", "넘김")}
    줄들 = [f"### 자동 승인 — 올림 {셈['올림']} · 보류 {셈['보류']} · 넘김 {셈['넘김']}", ""]
    줄들 += [f"- **{p}** {제목(m)} ({y})" for m, p, y in 결과]
    요약남기기(줄들)
    return 0


if __name__ == "__main__":
    sys.exit(main())
