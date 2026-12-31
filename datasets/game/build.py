"""Generate the table-heavy documents, render docx/pdf sources and write documents.json.

Run from the repository root: .venv/bin/python -m datasets.game.build
Every document is synthetic. The random seed is fixed, so text content is reproducible.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import random
import re

from datasets.game import history

HERE = Path(__file__).resolve().parent
FILES = HERE / "files"
SOURCES = HERE / "sources"
BOOKLET = HERE.parents[1] / "output" / "pdf" / "lighthouse-system-specs.pdf"
SEED = 7701


def table(headers, rows) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return "\n".join(lines)


def doc(title, meta, *blocks) -> str:
    return "\n\n".join([f"# {title}", meta, *blocks]) + "\n"


# ---------------------------------------------------------------- game data tables

def item_table(rng) -> str:
    fixed = {
        "렌즈·장비": [
            ["ITM_LEN_001", "견인 렌즈", "희귀", 1, "조선소 교환소 · 등유 인장 6개", "판매 불가", "귀속"],
            ["ITM_LEN_002", "구조 렌즈", "희귀", 1, "조선소 교환소 · 등유 인장 6개", "판매 불가", "귀속"],
        ],
        "소모품": [["ITM_CON_001", "귀항 연등", "일반", "99(보유 상한 9)", "조선소 교환소 · 등유 인장 3개", "판매 불가", "귀속"]],
        "장식": [
            ["ITM_DEC_001", "흰고래 선미기", "전설", 1, "조수탑 귀항 상자", "판매 불가", "귀속"],
            ["ITM_DEC_002", "황동 갈매기", "희귀", 1, "조선소 교환소 · 등유 인장 15개, 레벨 4", "판매 불가", "귀속"],
        ],
        "재료": [],
        "일지": [],
    }
    adjectives = ["녹슨", "바랜", "젖은", "갈라진", "윤이 나는", "오래된", "깊은 바다", "새벽", "소금 낀", "덧댄", "청동", "흰 산호"]
    plan = {
        "렌즈·장비": ("EQP", ["작살 촉", "랜턴 덮개", "갈고리 사슬", "방수 장갑", "항해 장화"], 30),
        "소모품": ("CON", ["구급 천", "따뜻한 차", "조명탄", "미끄럼 방지 가루", "신호 피리"], 20),
        "장식": ("DEC", ["돛 염료", "뱃머리 조각", "선실 등", "깃발", "닻 문양"], 24),
        "재료": ("MAT", ["리벳 뭉치", "선판 조각", "밧줄 타래", "톱니", "유리 조각", "도면 조각"], 40),
        "일지": ("LOG", ["항해일지 스티커", "일지 책갈피", "관찰 메모지"], 22),
    }
    grades = [("일반", 60), ("고급", 25), ("희귀", 12), ("전설", 3)]
    sources = ["1번 선대 자재 상자", "자재 창고 선반", "침수 도크 금고", "감독 인형 주간 상자", "항구 상점", "조수탑 귀항 상자", "선단 게시판 의뢰"]
    blocks = []
    for category, (code, nouns, count) in plan.items():
        rows = list(fixed[category])
        names = [f"{a} {n}" for a in adjectives for n in nouns]
        rng.shuffle(names)
        stack = {"EQP": 1, "CON": 99, "DEC": 1, "MAT": 999, "LOG": 99}[code]
        for index, name in enumerate(names[:count], start=101):
            grade = rng.choices([g for g, _ in grades], [w for _, w in grades])[0]
            price = {"일반": 5, "고급": 20, "희귀": 60, "전설": 0}[grade] + (rng.randrange(0, 5) if grade != "전설" else 0)
            rows.append([f"ITM_{code}_{index}", name, grade, stack, rng.choice(sources),
                         f"{price} 리벳" if price else "판매 불가", "귀속" if price == 0 or code in ("DEC", "EQP") else "선단 선물 가능"])
        blocks += [f"## {category}", table(["item_id", "이름", "등급", "최대 겹침", "획득처", "판매가", "거래"], rows)]
    return doc("아이템 데이터 테이블", "등대 원정대 0.9.0 · ItemTable · 2026.12.29 추출 · 경제파트", *blocks)


MONSTERS = [
    ("MOB_CRAB_01", "따개비 게", "1번 선대", 420, 20, 60, 22, "DG_CRAB"),
    ("MOB_JELLY_02", "등불 해파리", "자재 창고", 300, 0, 0, 28, "DG_JELLY"),
    ("MOB_DIVER_03", "녹슨 잠수부", "침수 도크", 1150, 45, 20, 34, "DG_DIVER"),
    ("MOB_EEL_04", "닻줄 뱀장어", "침수 도크", 860, 15, 0, 30, "DG_EEL"),
    ("MOB_GULL_05", "도둑 갈매기", "사무동", 260, 0, 0, 26, "DG_GULL"),
    ("MOB_FOREMAN_90", "감독 인형", "사무동", 9800, 60, 30, 40, "DG_FOREMAN"),
]


def monster_table() -> str:
    blocks = []
    for label, hp, armor, rivet in (("일반 편성(2인)", 1.0, 0, 1.0), ("단독 편성(1인)", 0.6, 0, 1.0), ("밀물 강화", 1.15, 10, 1.2)):
        rows = [[mob, name, zone, round(base_hp * hp), base_def + armor, front, level, round(base_hp * rivet / 60), group]
                for mob, name, zone, base_hp, base_def, front, level, group in MONSTERS]
        blocks += [f"## {label}", table(["mob_id", "이름", "구역", "체력", "방어력", "front_armor", "권장 공격력 기준", "평균 리벳", "drop_group"], rows)]
    return doc("몬스터 데이터 테이블", "등대 원정대 0.9.0 · MonsterTable · 2026.12.29 추출 · 전투파트",
               "## 적용 규칙\n참여 인원이 1명이면 단독 편성을 쓴다. 밀물 2분 동안 새로 등장하는 개체만 밀물 강화 값을 받는다.", *blocks)


def drop_table() -> str:
    groups = {
        "DG_CRAB": [("ITM_MAT_101", 55), ("ITM_MAT_102", 30), ("ITM_CON_101", 14), ("ITM_DEC_101", 1)],
        "DG_JELLY": [("ITM_MAT_103", 60), ("ITM_CON_102", 35), ("ITM_LOG_101", 5)],
        "DG_DIVER": [("ITM_MAT_104", 45), ("ITM_MAT_105", 30), ("ITM_EQP_101", 20), ("ITM_EQP_102", 5)],
        "DG_EEL": [("ITM_MAT_106", 70), ("ITM_CON_103", 25), ("ITM_DEC_102", 5)],
        "DG_GULL": [("ITM_LOG_102", 80), ("ITM_DEC_103", 20)],
        "DG_FOREMAN": [("ITM_MAT_107", 40), ("ITM_EQP_103", 30), ("ITM_DEC_104", 22), ("ITM_DEC_105", 8)],
    }
    blocks = []
    for group, rows in groups.items():
        assert sum(weight for _, weight in rows) == 100
        blocks += [f"## {group}", table(["drop_group", "item_id", "가중치", "한 번에 지급하는 수량"],
                                        [[group, item, weight, "1~3" if "MAT" in item else 1] for item, weight in rows])]
    return doc("전리품 확률 테이블", "등대 원정대 0.9.0 · DropTable · 2026.12.29 추출 · 경제파트",
               "## 추첨 규칙\n몬스터 한 마리마다 참여한 대원별로 한 번씩 추첨한다. 각 drop_group의 가중치 합은 100이다.", *blocks)


def string_table() -> str:
    groups = {
        "선실 보관함": [("INV_3001", "선실 보관함", "Cabin Storage"), ("INV_3002", "보유 리벳", "Rivets"), ("INV_3003", "닫기", "Close"),
                  ("INV_3010", "전체", "All"), ("INV_3011", "렌즈·장비", "Gear"), ("INV_3012", "소모품", "Consumables"), ("INV_3013", "장식", "Decor"),
                  ("INV_3014", "일지", "Logbook"), ("INV_3020", "획득순", "Newest"), ("INV_3021", "등급순", "Grade"), ("INV_3022", "이름순", "Name"),
                  ("INV_3023", "수량순", "Quantity"), ("INV_3030", "사용 {0} / {1}", "Used {0} / {1}"), ("INV_3040", "렌즈", "Lens"),
                  ("INV_3041", "선미 장식", "Stern"), ("INV_3050", "획득처", "Found in"), ("INV_3060", "장착", "Equip"), ("INV_3061", "사용", "Use"),
                  ("INV_3062", "버리기", "Discard"), ("INV_3090", "보관함이 가득 찼습니다", "Storage is full"), ("INV_3091", "보관함이 갱신되었습니다", "Storage updated"),
                  ("INV_3092", "아직 보관한 물건이 없습니다", "Nothing stored"), ("INV_3093", "장착할 장비가 없습니다", "No gear"),
                  ("INV_3094", "소모품이 없습니다", "No consumables"), ("INV_3095", "장식이 없습니다", "No decor"), ("INV_3096", "모은 일지가 없습니다", "No entries")],
        "채팅": [("CHT_4101", "여기로!", "Over here!"), ("CHT_4102", "기다려 줘", "Wait for me"), ("CHT_4103", "지금!", "Now!"), ("CHT_4104", "살려줘", "Help!"),
               ("CHT_4105", "내가 당길게", "I'll pull"), ("CHT_4106", "준비 끝", "Ready"), ("CHT_4107", "고마워", "Thanks"), ("CHT_4108", "다시 하자", "Again"),
               ("CHT_4201", "메시지를 너무 빨리 보냈습니다. {0}초 뒤에 다시 보내 주세요", "Too fast. Wait {0}s"),
               ("CHT_4301", "채팅에 다시 연결하는 중", "Reconnecting chat"), ("CHT_4302", "상대가 접속 중이 아닙니다", "Player is offline"),
               ("CHT_4303", "채팅 이용이 제한된 상태입니다", "Chat restricted"), ("CHT_4304", "외부 주소는 보낼 수 없습니다", "Links are blocked")],
        "전투": [("CBT_1001", "가드가 깨졌습니다", "Guard broken"), ("CBT_1002", "완벽 가드", "Perfect guard"), ("CBT_1003", "동료를 일으키는 중", "Reviving"),
               ("CBT_1004", "구조를 기다리는 중 {0}초", "Waiting {0}s"), ("CBT_1005", "리벳 {0}개를 떨어뜨렸습니다", "Dropped {0} rivets"), ("CBT_1006", "밀물 30초 전", "Tide in 30s")],
        "매칭": [("MM_2001", "함께 갈 대원을 찾고 있습니다", "Finding a crewmate"), ("MM_2002", "배를 준비하고 있습니다", "Preparing ship"),
               ("MM_2003", "조수탑으로 향합니다", "Heading to the tower"), ("MM_2004", "연습 항로를 이용해 보세요", "Try a practice route")],
        "귀항과 수령": [("RWD_5001", "보상을 확인하고 있습니다", "Checking rewards"), ("RWD_5002", "선장 우편함으로 보내는 중", "Sending to Captain's mailbox"),
                   ("RWD_5003", "상자를 보관 중입니다. 창고에 한 칸을 비워 주세요", "Box on hold"), ("RWD_5004", "수령 상태 다시 보기", "Check status"),
                   ("RWD_5005", "교환 조건이 바뀌었습니다", "Price changed"), ("RWD_5006", "인장 {0}개 더 필요", "Need {0} more seals")],
    }
    zones = ["1번 선대", "자재 창고", "침수 도크", "사무동", "귀환 부두", "검조 회랑", "양안 수문", "정비 계단", "종실"]
    hints = [("입장", "에 들어섭니다", "Entering"), ("목표", "의 장치를 작동하세요", "Activate the device"), ("완료", "의 작업을 마쳤습니다", "Area cleared"),
             ("경고", "에 물이 차오릅니다", "Water rising"), ("복귀", "의 정비 지점을 켰습니다", "Checkpoint lit")]
    groups["구역 안내"] = [(f"ZON_{6000 + z * 10 + h}", zone + tail, f"{en} ({zone})")
                       for z, zone in enumerate(zones) for h, (_, tail, en) in enumerate(hints)]
    blocks = []
    for name, rows in groups.items():
        blocks += [f"## {name}", table(["문자열 ID", "한국어", "영어"], rows)]
    return doc("문자열 테이블", "등대 원정대 0.9.0 · StringTable · 2026.12.29 추출 · UI파트",
               "## 사용 규칙\n{0}, {1}은 실행 중 값으로 바꾼다. 문구를 바꾸면 ID는 유지하고 기획서의 참조를 함께 확인한다.", *blocks)


# ---------------------------------------------------------------- QA, CS, operations logs

def testcases() -> str:
    areas: dict[str, list[list]] = {}

    def add(area, priority, given, step, expected):
        rows = areas.setdefault(area, [])
        rows.append([f"TC-{area_codes[area]}-{len(rows) + 1:03}", priority, given, step, expected])

    area_codes = {"주간 한도": "ECO", "회피 판정": "DGE", "보관함": "INV", "채팅": "CHT", "렌즈 제작": "CRF", "매칭": "MM", "수령함": "BOX"}
    for label, pay, cap in (("일반", 3, 12), ("심해", 5, 15)):
        for held in sorted({0, pay, cap - pay, cap - pay + 1, cap - 1, cap}):
            gain = max(0, min(pay, cap - held))
            add("주간 한도", "P0", f"{label}, 이번 주 {held}개 획득", f"{label} 1회 처치", f"인장 {gain}개 지급, 누계 {held + gain}개, 상자 1개")
    for tick in (0, 35, 36, 83, 84, 105, 118, 119, 120, 121, 126, 130, 136, 137, 138, 139, 143):
        ok = 120 <= tick < 138
        add("회피 판정", "P0", "큰 물결 1회, 새 입력", f"{tick}틱에 회피 누름", "성공, 피해 없음" if ok else "실패, 138틱에 피해 1회")
    for used in (0, 59, 79, 80, 99, 100, 119, 120):
        for size in (80, 100, 120):
            if used <= size:
                add("보관함", "P1", f"전체 {size}칸 중 {used}칸 사용", "겹치지 않는 아이템 1개 획득",
                    "INV_3090 표시, 수령 대기" if used == size else f"사용 {used + 1}칸")
    for length in (1, 30, 59, 60, 61, 100):
        add("채팅", "P1", "일반 채널", f"{length}자 메시지 전송", "전송 성공" if length <= 60 else "60자에서 입력 차단")
    for count in (4, 5, 6, 8):
        add("채팅", "P1", "10초 구간 초기 상태", f"10초 안에 {count}개 전송", "모두 전송" if count <= 5 else "6번째부터 30초 전송 제한, CHT_4201")
    for balance in (0, 3, 5, 6, 7, 14, 15, 27):
        for name, price in (("견인 렌즈", 6), ("황동 갈매기", 15)):
            add("렌즈 제작", "P1", f"잔액 인장 {balance}개, 레벨 4, 미보유", f"{name} 제작",
                f"성공, 잔액 {balance - price}개" if balance >= price else f"실패, RWD_5006에 {price - balance}개 표시")
    for wait, state in ((10, "상대를 계속 탐색"), (29, "레벨 차이 2 이내 우선"), (31, "레벨 제한 해제"), (89, "상대를 계속 탐색"), (91, "연습 항로 안내")):
        add("매칭", "P1", "자동 매칭, 상대 없음", f"{wait}초 대기", state)
    for count in (0, 49, 50, 99, 100):
        add("수령함", "P0", f"선장 우편함 {count}건", "심해 상자 발송", "발송 대기, 자리 확보 후 등록" if count >= 100 else f"우편함 {count + 1}건")
    for attempt, expected in ((1, "5초 뒤 재전송"), (2, "30초 뒤 재전송"), (3, "120초 뒤 재전송"), (4, "운영 대기열 이동")):
        add("수령함", "P0", f"발송 응답 유실 {attempt}회째", "같은 상자 번호 처리 확인", expected)
    blocks = []
    for area, rows in areas.items():
        blocks += [f"## {area}", table(["TC", "우선순위", "전제", "절차", "기대 결과"], rows)]
    return doc("0.8.4 시험 케이스 목록", "QA팀 · QA-TC-084 · 2026.12.28 추출", *blocks)


KNOWN_BUGS = {
    931: ("2026-10-28", "S2", "종료", "서버", "수문 손잡이를 동시에 잡으면 진행이 멈춤", "0.8.1"),
    987: ("2026-11-21", "S2", "종료", "클라이언트", "우편 지연 중 결과창에 인장 0개로 표시", "0.8.2"),
    1074: ("2026-12-19", "S1", "수정 확인", "서버", "DRAINING 채널 좌석이 매칭에 합산(OPS-32)", "0.8.4-RC3"),
    1088: ("2026-12-21", "S3", "수정 확인", "AI", "잠수부를 정비 지점까지 유인 가능", "0.9.0-dev"),
    1093: ("2026-12-22", "S3", "진행 중", "AI", "감긴 대상이 접속 종료하면 뱀장어 정지", "0.9.0-dev"),
    1102: ("2026-12-26", "S2", "진행 중", "클라이언트", "재접속 후 큰 물결 고리가 두 번 재생", "0.8.4-RC4"),
    1107: ("2026-12-28", "S1", "조사 중", "서버", "같은 상자 번호가 우편함에 두 번 표시", "0.8.4-RC4"),
    1110: ("2026-12-28", "S2", "수정 확인", "서버", "DRAINING 전환 직후 3초간 좌석 합산", "0.8.4-RC4"),
}


def bug_export(rng) -> str:
    areas = {"클라이언트": ["보관함 정렬", "귀항 화면", "채팅창", "조준 고정 표시", "조수 시계", "준비 버튼", "설정 저장", "감정 표현"],
             "서버": ["원정 예약", "정산 영수증", "우편 발송", "선단 게시판", "주간 초기화", "재접속 복원", "교환소 거래"],
             "전투": ["갈고리 끌기", "랜턴 가드", "차지 작살", "구조 조작", "피격 경직", "닻 던지기 예고"],
             "AI": ["따개비 게 배회", "해파리 방전", "갈매기 도주", "감독 인형 소환", "잠수부 추적"],
             "레벨": ["1번 선대 윈치", "자재 창고 선반", "침수 도크 사다리", "검조 회랑 물문", "정비 계단 지점"]}
    symptoms = ["반응이 한 번 늦음", "글자가 잘림", "두 번 실행됨", "재접속 뒤 초기 상태로 돌아감", "소리가 나지 않음", "표시가 남아 있음", "간헐적으로 입력을 받지 않음", "좌표가 어긋남"]
    conditions = ["패드 사용 시", "1280×720 해상도에서", "지연 250ms 환경에서", "파티장이 먼저 나간 뒤", "밀물 전환 중", "전멸 후 재도전에서", "창 모드 전환 뒤", "장시간 접속 후"]
    rows, start = [], date(2026, 11, 2)
    seen = set()
    for number in range(960, 1131):
        if number in KNOWN_BUGS:
            rows.append([f"LH-{number:04}", *KNOWN_BUGS[number]])
            continue
        while True:
            part = rng.choice(list(areas))
            title = f"{rng.choice(conditions)} {rng.choice(areas[part])} {rng.choice(symptoms)}"
            if title not in seen:
                seen.add(title)
                break
        day = start + timedelta(days=(number - 960) * 57 // 170)
        old = day < date(2026, 12, 14)
        severity = rng.choices(["S2", "S3", "S4"], [15, 50, 35])[0]
        status = rng.choices(["종료", "보류", "재현 불가"], [80, 10, 10])[0] if old else rng.choices(["접수", "진행 중", "수정 확인", "종료"], [25, 30, 25, 20])[0]
        build = "0.8.2" if day < date(2026, 11, 12) else "0.8.3" if day < date(2026, 12, 14) else rng.choice(["0.8.4-RC2", "0.8.4-RC3", "0.8.4-RC4", "0.9.0-dev"])
        rows.append([f"LH-{number:04}", day.isoformat(), severity, status, part, title, build])
    rows = [[f"LH-{931:04}", *KNOWN_BUGS[931]], *rows]
    blocks = []
    for month, label in (("2026-10", "2026년 10월"), ("2026-11", "2026년 11월"), ("2026-12", "2026년 12월")):
        blocks += [f"## {label} 등록", table(["번호", "등록일", "심각도", "상태", "파트", "제목", "빌드"], [r for r in rows if r[1].startswith(month)])]
    return doc("버그 트래커 추출", "QA팀 · 추출 2026.12.29 18:00 · LH 프로젝트", *blocks)


def cs_tickets(rng) -> str:
    kinds = [
        ("RWD", "일반 상자가 보이지 않는다고 문의", "항구 창고를 획득 시각순으로 확인하도록 안내"),
        ("RWD", "심해 상자 도착 지연 문의", "발송 상태 확인 후 선장 우편함 재확인 안내"),
        ("RWD", "이번 주 인장이 0개로 표시된다는 문의", "주간 한도 도달과 수요일 05시 초기화 안내"),
        ("ACC", "로그인 다중 인증 기기를 바꿨다는 문의", "본인 확인 후 플랫폼으로 이관"),
        ("PAY", "결제 영수증 재발급 요청", "결제 내역 확인 후 사업 담당 이관"),
        ("BUG", "재접속 뒤 화면이 멈춘다는 신고", "기기 정보와 시각을 받아 QA 이관"),
        ("BUG", "패드 진동이 계속 울린다는 신고", "설정 재저장 안내, 재현 영상 요청"),
        ("RPT", "광고 귓속말 신고", "대화 첨부 확인 후 운영 검토"),
        ("RPT", "선단 채팅 욕설 신고", "앞뒤 20줄 확인 후 제한 처리"),
        ("RWD", "귀항 연등이 사라졌다는 문의", "귀항 시 사용 설정 여부와 소모 기록 확인"),
    ]
    needles = {
        "CS-12031": ["2026-12-19 19:24", "RWD", "야간", "같은 원정을 세 대원이 신고(CS-42 인계)", "원정 단위로 연결하고 대원별 확인", "보류"],
        "CS-12088": ["2026-12-23 11:02", "RWD", "주간", "심해 상자 2개 표시, 원정 번호 EXP-20261223-S04-000812", "LH-1107로 연결, 상자 개봉 보류 안내", "이관"],
        "CS-12140": ["2026-12-27 20:21", "BUG", "야간", "채팅이 10분 넘게 연결되지 않음", "OPS-35 공지 발송, 게임 진행 정상 안내", "완료"],
        "CS-12151": ["2026-12-28 09:40", "RWD", "주간", "일본 거주 이용자가 주간 초기화 시각 문의", "한국시간 수요일 05시 기준 안내", "완료"],
    }
    rows = []
    for index in range(220):
        number = f"CS-{12001 + index}"
        if number in needles:
            rows.append([number, *needles[number]])
            continue
        day = date(2026, 12, 14) + timedelta(days=index * 16 // 220)
        kind, summary, action = rng.choice(kinds)
        hour, minute = rng.randrange(8, 23), rng.randrange(60)
        detail = f"{summary} ({rng.choice(['PC', '노트북', '패드 사용', '휴대 콘솔 시험판'])}, 레벨 {rng.randrange(1, 7)})"
        rows.append([number, f"{day.isoformat()} {hour:02}:{minute:02}", kind, "야간" if hour >= 18 else "주간", detail, action,
                     rng.choices(["완료", "보류", "이관"], [75, 10, 15])[0]])
    blocks = []
    for label, low, high in (("12월 14일~19일", "2026-12-14", "2026-12-20"), ("12월 20일~25일", "2026-12-20", "2026-12-26"), ("12월 26일~29일", "2026-12-26", "2027-01-01")):
        blocks += [f"## {label}", table(["접수 번호", "접수 시각", "분류", "근무조", "요약", "처리", "상태"], [r for r in rows if low <= r[1][:10] < high])]
    return doc("12월 고객지원 상담 기록", "CS팀 · 추출 2026.12.29 · 개인정보를 제거한 내부 열람본", *blocks)


def ops_daily(rng) -> str:
    notes = {4: "심해 난이도 방송 노출", 12: "점검 없음", 19: "OPS-32 입장 지연", 23: "심해 상자 중복 표시 첫 문의", 27: "OPS-35 채팅 재접속 폭주", 29: "0.8.4 연기 결정"}
    rows = []
    for day in range(1, 30):
        current = date(2026, 12, day)
        weekend = current.weekday() >= 5
        dau = 18000 + day * 190 + (4200 if weekend else 0) + rng.randrange(-600, 600)
        fail = {19: 1.8, 27: 0.6}.get(day, round(rng.uniform(0.2, 0.7), 2))
        mail = {23: 41, 27: 12}.get(day, rng.randrange(3, 10))
        rows.append([current.isoformat(), "월화수목금토일"[current.weekday()], f"{dau:,}", f"{int(dau * 0.19):,}", f"{int(dau * 1.35):,}", f"{fail}%", f"{mail}초", notes.get(day, "-")])
    return doc("12월 일일 운영 지표", "데이터 분석 · OPS-DAILY-2612 · 2026.12.30 09:00 집계",
               "## 정의\n매칭 실패율은 좌석 예약 실패 건수를 예약 시도로 나눈 값이다. 우편 지연은 정산부터 수령함 등록까지의 p95다.",
               "## 일자별\n" + "\n" + table(["날짜", "요일", "일일 이용자", "최고 동시 접속", "원정 수", "매칭 실패율", "우편 지연 p95", "비고"], rows))


def generate() -> None:
    rng = random.Random(SEED)
    outputs = {
        "data_item_table.md": item_table(rng),
        "data_monster_table.md": monster_table(),
        "data_drop_table.md": drop_table(),
        "data_string_table.md": string_table(),
        "qa_testcases_084.md": testcases(),
        "qa_bug_export.md": bug_export(rng),
        "cs_tickets_12.md": cs_tickets(rng),
        "ops_daily_12.md": ops_daily(rng),
        **history.documents(table, doc),
    }
    for name, body in outputs.items():
        (FILES / name).write_text(body, encoding="utf-8")


# ---------------------------------------------------------------- rendering

def blocks_of(markdown: str):
    """Yield (kind, value) for headings, tables, code fences and paragraphs."""
    lines, index = markdown.splitlines(), 0
    while index < len(lines):
        line = lines[index]
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            yield "heading", (len(heading[1]), heading[2])
        elif line.startswith("```"):
            code = []
            index += 1
            while not lines[index].startswith("```"):
                code.append(lines[index])
                index += 1
            yield "code", code
        elif line.startswith("|"):
            rows = []
            while index < len(lines) and lines[index].startswith("|"):
                cells = [c.strip() for c in lines[index].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                index += 1
            yield "table", rows
            continue
        elif line.strip():
            yield "text", line.strip()
        index += 1


def render_docx(source: Path, target: Path) -> None:
    import docx

    document = docx.Document()
    document.core_properties.created = document.core_properties.modified = datetime(2026, 12, 30)
    for kind, value in blocks_of(source.read_text(encoding="utf-8")):
        if kind == "heading":
            document.add_heading(value[1], level=value[0])
        elif kind == "table":
            grid = document.add_table(rows=len(value), cols=len(value[0]), style="Table Grid")
            for r, row in enumerate(value):
                for c, cell in enumerate(row):
                    grid.cell(r, c).text = cell
        elif kind == "code":
            document.add_paragraph("\n".join(value))
        else:
            document.add_paragraph(value)
    document.save(target)


def render_pdf(sources: list[Path], target: Path) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    ttf = Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf")
    if ttf.exists():
        font = "AppleGothic"
        pdfmetrics.registerFont(TTFont(font, str(ttf)))
    else:
        font = "HYGothic-Medium"
        pdfmetrics.registerFont(UnicodeCIDFont(font))
    body = ParagraphStyle("body", fontName=font, fontSize=9.5, leading=15, spaceAfter=5)
    cell = ParagraphStyle("cell", fontName=font, fontSize=8, leading=11)
    heads = {n: ParagraphStyle(f"h{n}", fontName=font, fontSize=size, leading=size * 1.5, spaceBefore=8, spaceAfter=6,
                               textColor=colors.HexColor("#0a3d4f")) for n, size in ((1, 17), (2, 13), (3, 11))}
    story = []
    width = A4[0] - 84
    for number, source in enumerate(sources):
        if number:
            story.append(PageBreak())
        for kind, value in blocks_of(source.read_text(encoding="utf-8")):
            if kind == "heading":
                story.append(Paragraph(escape(value[1]), heads[min(value[0], 3)]))
            elif kind == "table":
                weights = [max(4, min(30, max(len(row[c]) for row in value))) for c in range(len(value[0]))]
                grid = Table([[Paragraph(escape(c), cell) for c in row] for row in value],
                             colWidths=[width * w / sum(weights) for w in weights], repeatRows=1)
                grid.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#8aa0a8")),
                                          ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce8ec")),
                                          ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                story += [grid, Spacer(1, 7)]
            elif kind == "code":
                story.append(Preformatted("\n".join(value), ParagraphStyle("code", parent=cell, fontSize=7, leading=9)))
            else:
                story.append(Paragraph(escape(value), body))
    target.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(target), pagesize=A4, leftMargin=42, rightMargin=42, invariant=1).build(story)


# ---------------------------------------------------------------- manifest

ACL = {
    "make": ["g:dev", "g:design", "g:qa"],          # production teams
    "tech": ["g:dev", "g:qa"],
    "all": ["g:dev", "g:design", "g:qa", "g:hr", "u:u_exec1"],
    "hr": ["g:hr"],
    "hr_exec": ["g:hr", "u:u_exec1"],
    "exec": ["u:u_exec1"],
    "biz": ["u:u_exec1", "g:design"],
    "alpha": ["g:proj_alpha", "u:u_exec1"],
}

# id, title, extension, classification, acl, category, author, date, family, version
DOCUMENTS = [
    ("sys_combat", "전투 시스템 기획서", "md", "confidential", "make", "manual", "u_des3", "12-24", "sys_combat", 1),
    ("sys_monster_ai", "몬스터 AI 시스템 기획서", "md", "confidential", "make", "manual", "u_des3", "12-26", "sys_monster_ai", 1),
    ("sys_inventory_v1", "인벤토리 UI 기획서 v1", "md", "confidential", "make", "manual", "u_des2", "11-18", "sys_inventory", 1),
    ("sys_inventory_v2", "인벤토리 UI 기획서 v2", "md", "confidential", "make", "manual", "u_des2", "12-23", "sys_inventory", 2),
    ("sys_chat", "채팅 시스템 기획서", "md", "confidential", "make", "manual", "u_des1", "12-27", "sys_chat", 1),
    ("sys_matchmaking", "매칭·출항 시스템 기획서", "md", "confidential", "make", "manual", "u_dev2", "12-22", "sys_matchmaking", 1),
    ("sys_mail", "선장 우편함·항구 창고 시스템 기획서", "md", "confidential", "make", "manual", "u_des2", "12-29", "sys_mail", 1),
    ("lv_shipyard", "난파 조선소 레벨 기획서", "md", "confidential", "make", "general", "u_des1", "12-29", "lv_shipyard", 1),
    ("event_lantern", "귀항 연등 축제 이벤트 기획", "md", "confidential", "make", "general", "u_des2", "12-28", "event_lantern", 1),
    ("data_item_table", "아이템 데이터 테이블", "md", "confidential", "make", "general", "u_des2", "12-29", "data_item", 1),
    ("data_monster_table", "몬스터 데이터 테이블", "md", "confidential", "make", "general", "u_des3", "12-29", "data_monster", 1),
    ("data_drop_table", "전리품 확률 테이블", "md", "confidential", "make", "general", "u_des2", "12-29", "data_drop", 1),
    ("data_string_table", "문자열 테이블", "md", "internal", "make", "general", "u_des2", "12-29", "data_string", 1),
    ("patch_082", "패치 노트 0.8.2", "md", "internal", "all", "general", "u_des1", "11-12", "patch_082", 1),
    ("patch_083", "패치 노트 0.8.3", "md", "internal", "all", "general", "u_des1", "11-30", "patch_083", 1),
    ("patch_084", "패치 노트 0.8.4 배포 예정 안내", "md", "internal", "all", "general", "u_des1", "12-28", "patch_084", 1),
    ("oncall_runbook", "서버 당직 런북", "md", "confidential", "tech", "manual", "u_dev2", "12-28", "oncall", 1),
    ("incident_ops29", "장애 회고 OPS-29 보상 우편 지연", "md", "internal", "tech", "general", "u_dev3", "11-30", "ops29", 1),
    ("incident_ops35", "장애 회고 OPS-35 채팅 재접속 폭주", "md", "internal", "tech", "general", "u_dev3", "12-28", "ops35", 1),
    ("api_expedition", "원정 서버 API 명세", "md", "confidential", "tech", "manual", "u_dev2", "12-20", "api_expedition", 1),
    ("db_schema", "게임 데이터베이스 설계 메모", "md", "confidential", "tech", "manual", "u_dev3", "12-15", "db_schema", 1),
    ("qa_plan_084", "0.8.4 QA 시험 계획", "md", "internal", "make", "manual", "u_qa1", "12-28", "qa_plan_084", 1),
    ("qa_testcases_084", "0.8.4 시험 케이스 목록", "md", "internal", "make", "general", "u_qa1", "12-28", "qa_tc_084", 1),
    ("qa_bug_export", "버그 트래커 추출", "md", "internal", "make", "general", "u_qa1", "12-29", "qa_bugs", 1),
    ("cs_guide", "고객지원 응대 가이드", "md", "internal", "make", "manual", "u_qa1", "12-26", "cs_guide", 1),
    ("cs_tickets_12", "12월 고객지원 상담 기록", "md", "confidential", "make", "general", "u_qa1", "12-29", "cs_tickets", 1),
    ("ops_daily_12", "12월 일일 운영 지표", "md", "confidential", "tech", "general", "u_dev4", "12-30", "ops_daily", 1),
    ("min_ui_1222", "UI 검토 회의록 12월 22일", "docx", "internal", "make", "general", "u_des2", "12-22", "min_ui_1222", 1),
    ("min_cbt_1223", "전투 주간 회의록 12월 23일", "docx", "internal", "make", "general", "u_des3", "12-23", "min_cbt_1223", 1),
    ("min_soc_1227", "소셜 긴급 회의록 12월 27일", "docx", "internal", "make", "general", "u_des1", "12-27", "min_soc_1227", 1),
    ("min_eco_1228", "경제 회의록 12월 28일", "docx", "internal", "make", "general", "u_des2", "12-28", "min_eco_1228", 1),
    ("min_release_1229", "릴리스 판정 회의록 12월 29일", "docx", "internal", "make", "general", "u_qa1", "12-29", "min_release_1229", 1),
    ("min_lead_1230", "리드 회의록 12월 30일", "docx", "confidential", "make", "general", "u_des1", "12-30", "min_lead_1230", 1),
    ("hr_leave", "휴가 운영 규정", "pdf", "internal", "all", "policy", "u_hr1", "07-01", "hr_leave", 1),
    ("hr_remote", "재택·유연근무 규정", "pdf", "internal", "all", "policy", "u_hr1", "09-01", "hr_remote", 1),
    ("hr_travel_v1", "출장비 정산 규정 v1", "pdf", "internal", "all", "policy", "u_hr2", "03-01", "hr_travel", 1),
    ("hr_travel_v2", "출장비 정산 규정 v2", "pdf", "internal", "all", "policy", "u_hr2", "12-15", "hr_travel", 2),
    ("hr_security", "정보보안 지침", "pdf", "internal", "all", "policy", "u_hr2", "10-15", "hr_security", 1),
    ("hr_review", "성과 평가 제도 안내", "pdf", "internal", "all", "policy", "u_hr1", "11-01", "hr_review", 1),
    ("hr_welfare", "복리후생 안내", "pdf", "internal", "all", "general", "u_hr2", "12-01", "hr_welfare", 1),
    ("hr_recruit", "채용 인터뷰 가이드", "pdf", "confidential", "hr", "manual", "u_hr1", "10-20", "hr_recruit", 1),
    ("hr_salary_band", "2027 직급별 급여 밴드", "pdf", "restricted", "hr_exec", "policy", "u_hr1", "12-18", "hr_salary_band", 1),
    ("biz_roadmap", "2027년 사업 로드맵", "docx", "confidential", "biz", "general", "u_exec1", "12-19", "biz_roadmap", 1),
    ("biz_kpi_q4", "2026년 4분기 지표 보고", "docx", "confidential", "exec", "general", "u_exec1", "12-30", "biz_kpi_q4", 1),
    ("contract_sound", "사운드 제작 외주 계약 요약", "docx", "confidential", "biz", "contract", "u_exec1", "11-02", "contract_sound", 1),
    ("contract_publish", "일본 퍼블리싱 계약 조건 요약", "docx", "restricted", "exec", "contract", "u_exec1", "12-12", "contract_publish", 1),
    ("proj_north", "차기작 콘셉트 북쪽 항로", "docx", "confidential", "alpha", "general", "u_des1", "12-16", "proj_north", 1),
]
DOCUMENTS += history.MANIFEST


def entry(doc_id, title, ext, classification, acl, category, author, day, family, version) -> dict:
    return {
        "id": doc_id, "title": title, "tenant_id": "acme_games", "classification": classification,
        "file": f"files/{doc_id}.{ext}", "source_type": ext,
        "acl": [{"principal_type": "group" if kind == "g" else "user", "principal_id": name, "effect": "allow"}
                for kind, name in (item.split(":") for item in ACL[acl])],
        "meta": {"author": author, "updated_at": f"2026-{day}T09:00:00+09:00", "family_id": f"fam_{family}",
                 "version": version, "category": category},
    }


def build() -> None:
    generate()
    for row in DOCUMENTS:
        doc_id, ext = row[0], row[2]
        if ext == "docx":
            render_docx(SOURCES / f"{doc_id}.md", FILES / f"{doc_id}.docx")
        elif ext == "pdf":
            render_pdf([SOURCES / f"{doc_id}.md"], FILES / f"{doc_id}.pdf")
    render_pdf([FILES / f"{name}.md" for name in
                ("sys_combat", "sys_monster_ai", "sys_inventory_v2", "sys_chat", "sys_matchmaking", "sys_mail", "lv_shipyard")], BOOKLET)
    manifest = HERE / "documents.json"
    added = {row[0] for row in DOCUMENTS}
    kept = [d for d in json.loads(manifest.read_text(encoding="utf-8")) if d["id"] not in added]
    manifest.write_text(json.dumps(kept + [entry(*row) for row in DOCUMENTS], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(kept) + len(DOCUMENTS)} documents")


if __name__ == "__main__":
    build()
