#!/usr/bin/env python3
"""選手が見える時間：区間ごとの時間差推定・タスキ切れ影響・見通し概算。

入力: data/course_pointcloud_500m_road.csv, data/race_results_overall_102.csv,
      data/section_winners_102.csv
出力: data/viewing_time_by_section.csv, data/viewing_time_by_point.csv
"""
import csv
import math
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"


def hms_to_sec(s):
    p = [int(x) for x in s.strip().split(":")]
    if len(p) == 3:
        return p[0] * 3600 + p[1] * 60 + p[2]
    return p[0] * 60 + p[1]


def fmt_min(sec):
    return round(sec / 60.0, 1)


# ---- 成績データ ----
results = []
with open(DATA / "race_results_overall_102.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["overall_rank"] == "OP":
            continue
        results.append(r)

for r in results:
    r["total_sec"] = hms_to_sec(r["total_time"])
    r["out_sec"] = hms_to_sec(r["outbound_time"])
    r["ret_sec"] = hms_to_sec(r["return_time"])

leader = min(results, key=lambda r: r["total_sec"])
out_leader_sec = min(r["out_sec"] for r in results)
ret_leader_sec = leader["ret_sec"]  # 青山学院が復路も最速

for r in results:
    r["out_gap"] = r["out_sec"] - out_leader_sec
    # 復路スタート時刻のオフセット（往路10分超は一斉スタートで10分に圧縮）
    r["ret_start_offset"] = min(r["out_gap"], 600)
    r["mass_start"] = r["out_gap"] > 600
    # 復路ゴールの時計上の差（繰り上げの影響は未調整）
    r["goal_clock_gap_raw"] = r["ret_start_offset"] + r["ret_sec"] - ret_leader_sec

by_overall = sorted(results, key=lambda r: int(r["overall_rank"]))
by_outbound = sorted(results, key=lambda r: r["out_sec"])

print("往路ゴール差（実測）: 5位", by_outbound[4]["university"], by_outbound[4]["out_gap"],
      "10位", by_outbound[9]["university"], by_outbound[9]["out_gap"],
      "最後尾", by_outbound[-1]["university"], by_outbound[-1]["out_gap"])
print("総合差（記録）: 5位", by_overall[4]["total_sec"] - leader["total_sec"],
      "10位", by_overall[9]["total_sec"] - leader["total_sec"],
      "最後尾", by_overall[-1]["total_sec"] - leader["total_sec"])
print("復路一斉スタート対象:", [r["university"] for r in results if r["mass_start"]])
clock_sorted = sorted(results, key=lambda r: r["goal_clock_gap_raw"])
print("復路ゴール時計差（未調整）上位3:", [(r["university"], r["goal_clock_gap_raw"]) for r in clock_sorted[-3:]])

# ---- 区間定義 ----
# section: (leg, from_to, distance_km, leg内累計開始km, leg内累計終了km, 終点中継所, 繰り上げ基準分)
SECTIONS = {
    1: ("往路", "大手町〜鶴見", 21.3, 0.0, 21.3, "鶴見", 10),
    2: ("往路", "鶴見〜戸塚", 23.1, 21.3, 44.4, "戸塚", 10),
    3: ("往路", "戸塚〜平塚", 21.4, 44.4, 65.8, "平塚", 15),
    4: ("往路", "平塚〜小田原", 20.9, 65.8, 86.7, "小田原", 15),
    5: ("往路", "小田原〜芦ノ湖", 20.8, 86.7, 107.5, "芦ノ湖（往路ゴール）", None),
    6: ("復路", "芦ノ湖〜小田原", 20.8, 0.0, 20.8, "小田原", 20),
    7: ("復路", "小田原〜平塚", 21.3, 20.8, 42.1, "平塚", 20),
    8: ("復路", "平塚〜戸塚", 21.4, 42.1, 63.5, "戸塚", 20),
    9: ("復路", "戸塚〜鶴見", 23.1, 63.5, 86.6, "鶴見", 20),
    10: ("復路", "鶴見〜大手町", 23.0, 86.6, 109.6, "大手町（ゴール）", None),
}
OUT_TOTAL_KM = 107.5
RET_TOTAL_KM = 109.6

# 芦ノ湖時点（往路終了）の実測差
out_gap_5 = by_outbound[4]["out_gap"]
out_gap_10 = by_outbound[9]["out_gap"]
out_gap_last = by_outbound[-1]["out_gap"]

# 復路：スタート時点の時計差（5位・10位は総合順位の大学、最後尾は最大オフセット=600秒）
ret_start_5 = by_overall[4]["ret_start_offset"]
ret_start_10 = by_overall[9]["ret_start_offset"]
ret_start_last = max(r["ret_start_offset"] for r in results)
# 復路ゴール時点の時計差
ret_goal_5 = by_overall[4]["goal_clock_gap_raw"]
ret_goal_10 = by_overall[9]["goal_clock_gap_raw"]
# 最後尾は繰り上げ調整後の概算（本文メソッド参照）：未調整最大値と調整後推定の両方を保持
ret_goal_last_raw = max(r["goal_clock_gap_raw"] for r in results)
# 繰り上げ対象（大東・立教）は鶴見で20分ちょうどに圧縮され、10区のペース差分だけ広がる
# ペース差は復路タイム差を距離比例で按分した概算
kuriage_teams = ["大東文化大学", "立教大学"]
adj_gaps = []
for r in results:
    if r["university"] in kuriage_teams:
        pace_diff_10 = (r["ret_sec"] - ret_leader_sec) * 23.0 / RET_TOTAL_KM
        adj_gaps.append(1200 + pace_diff_10)
    else:
        adj_gaps.append(r["goal_clock_gap_raw"])
ret_goal_last = max(adj_gaps)
print("復路ゴール時計差・最後尾 未調整", ret_goal_last_raw, "繰り上げ調整後概算", round(ret_goal_last))


def gap_at(leg, leg_km, which):
    """leg内の累計距離km地点での先頭との時間差（秒）の推定。距離比例モデル。"""
    if leg == "往路":
        end_gap = {"5": out_gap_5, "10": out_gap_10, "last": out_gap_last}[which]
        return end_gap * leg_km / OUT_TOTAL_KM
    else:
        start_gap = {"5": ret_start_5, "10": ret_start_10, "last": ret_start_last}[which]
        goal_gap = {"5": ret_goal_5, "10": ret_goal_10, "last": ret_goal_last}[which]
        return start_gap + (goal_gap - start_gap) * leg_km / RET_TOTAL_KM


# ---- 点群 ----
points = []
with open(DATA / "course_pointcloud_500m_road.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        r["section"] = int(r["section"])
        r["distance_from_start_m"] = float(r["distance_from_start_m"])
        r["lat"] = float(r["lat"])
        r["lon"] = float(r["lon"])
        points.append(r)
points.sort(key=lambda r: r["distance_from_start_m"])

# 区間スピード（区間優勝タイムから。最速選手の速度）
speed_kmh = {}
with open(DATA / "section_winners_102.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        sec = hms_to_sec(r["time"])
        speed_kmh[int(r["section"])] = float(r["distance_km"]) / (sec / 3600.0)

# ---- 見通し概算（曲率モデル）----
# 点群は500m間隔のため、500m未満の見通しは直接測れない。
# 代わりに各点の方向変化角θから曲率半径 R ≒ 500/(2 sin(θ/2)) を求め、
# カーブで視線が切れる距離 sight = 2√(2·R·w)（w=路肩から障害物までの横方向余裕5m）
# を見通し距離の概算とする。建物・樹木・観客の遮蔽は考慮しないため上限側の推定。
LATERAL_CLEARANCE_M = 5.0
SIGHT_CAP_M = 800.0
SIGHT_FLOOR_M = 60.0


def bearing(p, q):
    lat1, lat2 = math.radians(p["lat"]), math.radians(q["lat"])
    dlon = math.radians(q["lon"] - p["lon"])
    x = math.sin(dlon) * math.cos(lat2)
    y = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return math.degrees(math.atan2(x, y))


def ang_diff(a, b):
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def sight_distance(idx):
    """idxの点での見通し距離(m)の概算。方向変化角→曲率半径→視線が切れる距離。"""
    n = len(points)
    i = min(max(idx, 1), n - 2)
    theta = math.radians(ang_diff(bearing(points[i - 1], points[i]),
                                   bearing(points[i], points[i + 1])))
    if theta < math.radians(0.5):
        return SIGHT_CAP_M
    radius = 500.0 / (2.0 * math.sin(theta / 2.0))
    sight = 2.0 * math.sqrt(2.0 * radius * LATERAL_CLEARANCE_M)
    return min(max(sight, SIGHT_FLOOR_M), SIGHT_CAP_M)


# 往路/復路の境界（距離107.5km）でleg内距離を求める
OUT_END_M = 107500.0

point_rows = []
for i, p in enumerate(points):
    leg, _, _, leg_start_km, _, _, _ = SECTIONS[p["section"]]
    if leg == "往路":
        leg_km = p["distance_from_start_m"] / 1000.0
    else:
        leg_km = (p["distance_from_start_m"] - OUT_END_M) / 1000.0
    sight = sight_distance(i)
    speed_ms = speed_kmh[p["section"]] * 1000.0 / 3600.0
    visible_sec = sight / speed_ms
    gap_last = gap_at(leg, leg_km, "last")
    point_rows.append({
        "point_id": p["point_id"],
        "section": p["section"],
        "leg": leg,
        "distance_from_start_m": int(p["distance_from_start_m"]),
        "leader_pass_time": p["leader_pass_time"],
        "sight_distance_m_est": int(sight),
        "section_speed_kmh": round(speed_kmh[p["section"]], 1),
        "visible_seconds_est": round(visible_sec, 1),
        "gap_last_min_est": fmt_min(gap_last),
        "stay_time_min_est": fmt_min(gap_last),
    })

with open(DATA / "viewing_time_by_point.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(point_rows[0].keys()))
    w.writeheader()
    w.writerows(point_rows)

# ---- 区間表 ----
# 102回で実際に繰り上げが起きた中継所（Wikipedia第102回大会記事で確認）
KURIAGE_ACTUAL = {9: "あり（鶴見中継所で大東文化大学・立教大学）"}

section_rows = []
for sec in range(1, 11):
    leg, from_to, dist_km, leg_start, leg_end, relay, threshold = SECTIONS[sec]
    leg_mid = (leg_start + leg_end) / 2.0
    sec_points = [p for p in points if p["section"] == sec]
    times = [p["leader_pass_time"] for p in sec_points]
    gap_last_end = gap_at(leg, leg_end, "last")
    if threshold is None:
        kuriage_risk = "対象外（ゴール）"
    elif gap_last_end > threshold * 60:
        kuriage_risk = "推定では基準超過（繰り上げ見込み）"
    else:
        kuriage_risk = "推定では基準内"
    section_rows.append({
        "section": sec,
        "leg": leg,
        "from_to": from_to,
        "distance_km": dist_km,
        "leader_pass_time_range": f"{min(times)} 〜 {max(times)}" if times else "",
        "gap_5th_min_est_at_section_end": fmt_min(gap_at(leg, leg_end, "5")),
        "gap_10th_min_est_at_section_end": fmt_min(gap_at(leg, leg_end, "10")),
        "gap_last_min_est_at_section_end": fmt_min(gap_last_end),
        "kuriage_threshold_min_at_end_relay": threshold if threshold is not None else "",
        "kuriage_risk_est": kuriage_risk,
        "kuriage_102_actual": KURIAGE_ACTUAL.get(sec, "なし"),
        "stay_time_min_est_mid_section": fmt_min(gap_at(leg, leg_mid, "last")),
        "section_speed_kmh_winner": round(speed_kmh[sec], 1),
    })

with open(DATA / "viewing_time_by_section.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(section_rows[0].keys()))
    w.writeheader()
    w.writerows(section_rows)

for r in section_rows:
    print(r)

sights = [r["sight_distance_m_est"] for r in point_rows]
vis = [r["visible_seconds_est"] for r in point_rows]
print("見通し距離: min", min(sights), "max", max(sights), "mean", round(sum(sights)/len(sights)))
print("見えている秒数: min", min(vis), "max", max(vis), "mean", round(sum(vis)/len(vis), 1))
for sec in range(1, 11):
    vs = [r["visible_seconds_est"] for r in point_rows if r["section"] == sec]
    print(f"区間{sec}: 見えている秒数 平均{round(sum(vs)/len(vs),1)} 最大{max(vs)} 最小{min(vs)} 点数{len(vs)}")
