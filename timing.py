"""เลือกเวลาโพสต์: เริ่มจากช่วงพีคทั่วไปของคนไทย แล้วเรียนรู้จาก engagement จริงของเพจ

วิธีเรียนรู้
- ใช้เฉพาะโพสต์ที่ผ่านไปแล้ว >= 48 ชม. (ยอดนิ่งแล้ว)
- เทียบ engagement ของแต่ละโพสต์กับค่ากลางของสัปดาห์เดียวกัน เพื่อตัดผลจากยอดผู้ติดตามที่โตขึ้น
- ให้คะแนนแต่ละชั่วโมงแบบเฉลี่ยถ่วง (ชั่วโมงที่มีข้อมูลน้อยจะถูกดึงเข้าหาค่ากลาง)
- เลือกชั่วโมงที่ดีที่สุด เว้นห่างกันอย่างน้อย 2 ชม.
- บางวันจะลองชั่วโมงใหม่ 1 ช่อง (exploration) เพื่อไม่ให้ติดอยู่กับเวลาเดิม
"""

from __future__ import annotations

import random
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

# ช่วงที่คนไทยเล่น Facebook เยอะโดยทั่วไป เรียงจากสำคัญมากไปน้อย (ใช้จนกว่าจะมีข้อมูลของเพจเอง)
DEFAULT_SLOTS = ["20:00", "12:00", "22:00", "08:00", "17:30", "15:00"]
CANDIDATE_HOURS = range(6, 24)
MIN_GAP_HOURS = 2
MIN_POSTS_TO_LEARN = 15
EXPLORE_PROB = 0.25
SHRINK = 3  # ยิ่งมาก ยิ่งต้องมีข้อมูลเยอะก่อนจะเชื่อชั่วโมงนั้น


def engagement(stats: dict) -> int:
    return stats["reactions"] + 2 * stats["comments"] + 3 * stats["shares"]


def hour_scores(records: list[dict]) -> dict[int, tuple[float, int]]:
    """{ชั่วโมง: (คะแนนสัมพัทธ์, จำนวนโพสต์)}  คะแนน 1.0 = เท่าค่ากลาง"""
    by_week: dict[tuple, list[int]] = defaultdict(list)
    for r in records:
        by_week[datetime.fromisoformat(r["publish_at_local"]).isocalendar()[:2]].append(r["engagement"])

    rel_by_hour: dict[int, list[float]] = defaultdict(list)
    for r in records:
        dt = datetime.fromisoformat(r["publish_at_local"])
        median = statistics.median(by_week[dt.isocalendar()[:2]])
        rel_by_hour[dt.hour].append((r["engagement"] + 1) / (median + 1))

    return {
        h: ((sum(v) + SHRINK * 1.0) / (len(v) + SHRINK), len(v))
        for h, v in rel_by_hour.items()
    }


def _pick(hours_ranked: list[int], n: int, taken: list[int] | None = None) -> list[int]:
    chosen = list(taken or [])
    for h in hours_ranked:
        if len(chosen) >= n:
            break
        if all(abs(h - c) >= MIN_GAP_HOURS for c in chosen):
            chosen.append(h)
    return chosen


def plan_slots(day: date, n: int, measured: list[dict]) -> list[tuple[str, str]]:
    """คืน [(HH:MM, เหตุผล)] สำหรับวันนั้น เรียงตามเวลา (ผลเดิมทุกครั้งสำหรับวันเดียวกัน)"""
    rng = random.Random(day.isoformat())

    if len(measured) < MIN_POSTS_TO_LEARN:
        return sorted((t, "default") for t in DEFAULT_SLOTS[:n])

    scores = hour_scores(measured)
    # เลือกจากชั่วโมงที่มีข้อมูลจริงเท่านั้น ถ้าไม่พอค่อยเติมด้วยเวลาเริ่มต้น
    tested = sorted((h for h, (_, cnt) in scores.items() if cnt >= 2),
                    key=lambda h: scores[h][0], reverse=True)
    fallback = [int(t[:2]) for t in DEFAULT_SLOTS if int(t[:2]) not in tested]
    best = _pick(tested + fallback, n)

    reasons = {h: "learned" for h in best}
    if n >= 3 and rng.random() < EXPLORE_PROB:
        # แทนช่องที่คะแนนต่ำสุดด้วยชั่วโมงที่ยังมีข้อมูลน้อย
        keep = best[:-1]
        unexplored = sorted(
            (h for h in CANDIDATE_HOURS if h not in keep),
            key=lambda h: (scores.get(h, (1.0, 0))[1], rng.random()),
        )
        extra = _pick(unexplored, n, keep)[len(keep):]
        if extra:
            best = keep + extra
            reasons = {h: "learned" for h in keep} | {extra[0]: "explore"}

    return sorted((f"{h:02d}:{rng.randint(0, 20):02d}", reasons[h]) for h in best)


def summary(measured: list[dict]) -> str:
    if len(measured) < MIN_POSTS_TO_LEARN:
        return (f"ยังมีโพสต์ที่วัดผลได้ {len(measured)}/{MIN_POSTS_TO_LEARN} โพสต์ "
                f"— ใช้เวลาเริ่มต้น {', '.join(sorted(DEFAULT_SLOTS))} ไปก่อน")
    lines = ["| ชั่วโมง | คะแนน (1.0 = ค่ากลาง) | จำนวนโพสต์ |", "|---|---|---|"]
    for h, (s, cnt) in sorted(hour_scores(measured).items(), key=lambda x: -x[1][0]):
        lines.append(f"| {h:02d}:00 | {s:.2f} | {cnt} |")
    return "\n".join(lines)


def next_window(now: datetime, n: int, measured: list[dict], lead=timedelta(minutes=20),
                days: int = 1) -> list[tuple[datetime, str]]:
    """เวลาที่ต้องตั้งโพสต์ในช่วง [now+lead, now+horizon]  (days=1 -> 30 ชม., days=N -> N วัน)"""
    horizon = timedelta(hours=30) if days <= 1 else timedelta(days=days)
    out = []
    for offset in range(days + 1):
        day = (now + timedelta(days=offset)).date()
        for hhmm, why in plan_slots(day, n, measured):
            h, m = map(int, hhmm.split(":"))
            dt = datetime(day.year, day.month, day.day, h, m, tzinfo=now.tzinfo)
            if now + lead <= dt <= now + horizon:
                out.append((dt, why))
    return out
