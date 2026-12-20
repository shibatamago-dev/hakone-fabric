# シミュレーション版のデータを作るスクリプト（実測版とは別ファイル・別テーブル）
# 入力：data/crowd_samples_redo_102.csv（定点の最大値）、data/outputs/runner_positions_1min.csv（先頭の1分ごと位置）、
#       data/race_results_overall_102.csv（総合・往路・復路のタイム）
# 出力：data/outputs/crowd_sim_1min.csv、data/outputs/runner_positions_sim_1min.csv
# 注意：出力はすべてシミュレーション（推定）で、実測ではない。記事・レポートでは「シミュレーション」と明記する
# 混雑のカーブ：ピーク＝定点の最大値の中央値、先頭通過予想時刻を中心にガウス型（sigma=30分）、
#   地面＝ピークの15%、範囲は通過の120分前から60分後まで、1分ごと
# 大学の位置：往路・復路それぞれで、先頭の軌跡を各大学のタイム比で引き延ばす（等速比の仮定）
#   先頭の往路5:18:08・復路5:19:26に対する各大学の往路・復路タイムの比を使う

import math
import pandas as pd
from datetime import datetime, timedelta

BASE = "workspace/hakone-fabric-contest/data/"

def hms_to_seconds(s):
    h, m, sec = [int(x) for x in str(s).split(":")]
    return h * 3600 + m * 60 + sec

# --- 1. 混雑のシミュレーション ---
# 定点ごとの先頭通過予想時刻（最寄りチェックポイントの通過予想時刻。宮ノ下・二宮・横浜駅はチェックポイント間の直線補間による推定）
pass_times = {
    (1, "蒲田"): ("2026-01-02 08:44", "京急蒲田踏切跡08:44"),
    (2, "権太坂"): ("2026-01-02 09:41", "権太坂上信号09:41"),
    (3, "茅ヶ崎"): ("2026-01-02 10:57", "湘南大橋10:57"),
    (4, "二宮"): ("2026-01-02 11:32", "大磯警察署前11:22と国府津駅前11:43の間を直線補間した推定11:32"),
    (5, "宮ノ下"): ("2026-01-02 12:40", "大平台12:32と箱根小涌園前12:50の間を直線補間した推定12:40"),
    (6, "宮ノ下"): ("2026-01-03 08:32", "箱根小涌園前08:26と大平台08:37の間を直線補間した推定08:32"),
    (7, "二宮"): ("2026-01-03 09:45", "小田原中継所08:57と平塚中継所10:00の間を直線補間した推定09:45"),
    (8, "茅ヶ崎"): ("2026-01-03 10:35", "平塚中継所10:00と戸塚中継所11:04の間を直線補間した推定10:35"),
    (9, "横浜駅"): ("2026-01-03 11:45", "戸塚中継所11:04と鶴見中継所12:13の間を直線補間した推定11:45"),
    (10, "新八ツ山橋"): ("2026-01-03 12:18", "鶴見中継所12:13と六郷橋12:22の間を直線補間した推定12:18"),
}
coords = {
    "蒲田": (35.562723, 139.7183793), "権太坂": (35.4397054, 139.5726579),
    "茅ヶ崎": (35.3304100, 139.4063333), "二宮": (35.2987535, 139.2575905),
    "宮ノ下": (35.2421498, 139.0628686), "横浜駅": (35.4660109, 139.6226361),
    "新八ツ山橋": (35.6239047, 139.7379356),
}
crowd = pd.read_csv(BASE + "crowd_samples_redo_102.csv")
SIGMA_MIN = 30
rows = []
for _, r in crowd.iterrows():
    peak = (r["max_count_low"] + r["max_count_high"]) / 2
    base = peak * 0.15
    pt_str, basis = pass_times[(int(r["section"]), r["location"])]
    pt = datetime.strptime(pt_str, "%Y-%m-%d %H:%M")
    lat, lon = coords[r["location"]]
    for m in range(-120, 61):
        t = pt + timedelta(minutes=m)
        sim = base + (peak - base) * math.exp(-((m / SIGMA_MIN) ** 2))
        rows.append({
            "timestamp": t.strftime("%Y-%m-%d %H:%M"), "section": int(r["section"]),
            "location": r["location"], "latitude": lat, "longitude": lon,
            "crowd_sim": round(sim, 1), "crowd_peak": peak,
            "leader_pass_time": pt_str, "leader_pass_basis": basis,
            "is_simulated": 1,
        })
crowd_sim = pd.DataFrame(rows)
crowd_sim.to_csv(BASE + "outputs/crowd_sim_1min.csv", index=False)
print(f"crowd_sim_1min: {len(crowd_sim)} rows")

# --- 2. 大学ごとの位置シミュレーション ---
leader = pd.read_csv(BASE + "outputs/runner_positions_1min.csv", parse_dates=["timestamp"])
results = pd.read_csv(BASE + "race_results_overall_102.csv")
results = results[results["overall_rank"] != "OP"].copy()
leader_out_total = hms_to_seconds("5:18:08")
leader_ret_total = hms_to_seconds("5:19:26")

def interp_pos(track, when):
    track = track.sort_values("timestamp").reset_index(drop=True)
    if when <= track["timestamp"].iloc[0]:
        row = track.iloc[0]
        return row["leader_lat"], row["leader_lon"], row["section"]
    if when >= track["timestamp"].iloc[-1]:
        row = track.iloc[-1]
        return row["leader_lat"], row["leader_lon"], row["section"]
    idx = track["timestamp"].searchsorted(when)
    a, b = track.iloc[idx - 1], track.iloc[idx]
    span = (b["timestamp"] - a["timestamp"]).total_seconds()
    f = 0 if span == 0 else (when - a["timestamp"]).total_seconds() / span
    lat = a["leader_lat"] + f * (b["leader_lat"] - a["leader_lat"])
    lon = a["leader_lon"] + f * (b["leader_lon"] - a["leader_lon"])
    return round(lat, 6), round(lon, 6), int(a["section"])

out_track = leader[leader["timestamp"].dt.date.astype(str) == "2026-01-02"].copy()
ret_track = leader[leader["timestamp"].dt.date.astype(str) == "2026-01-03"].copy()
out_start = datetime(2026, 1, 2, 8, 0)
ret_start = datetime(2026, 1, 3, 8, 0)

sim_rows = []
for _, u in results.iterrows():
    ratio_out = hms_to_seconds(u["outbound_time"]) / leader_out_total
    ratio_ret = hms_to_seconds(u["return_time"]) / leader_ret_total
    # 往路：08:00から先頭の往路最終時刻まで
    for m in range(0, int((out_track["timestamp"].max() - out_start).total_seconds() // 60) + 1):
        t = out_start + timedelta(minutes=m)
        leader_t = out_start + timedelta(minutes=m / ratio_out)
        lat, lon, sec = interp_pos(out_track, leader_t)
        sim_rows.append({"timestamp": t.strftime("%Y-%m-%d %H:%M"), "university": u["university"],
                         "overall_rank": int(u["overall_rank"]), "leg": "outbound",
                         "section": sec, "sim_lat": lat, "sim_lon": lon, "is_simulated": 1})
    # 復路：08:00から先頭の復路最終時刻まで
    for m in range(0, int((ret_track["timestamp"].max() - ret_start).total_seconds() // 60) + 1):
        t = ret_start + timedelta(minutes=m)
        leader_t = ret_start + timedelta(minutes=m / ratio_ret)
        lat, lon, sec = interp_pos(ret_track, leader_t)
        sim_rows.append({"timestamp": t.strftime("%Y-%m-%d %H:%M"), "university": u["university"],
                         "overall_rank": int(u["overall_rank"]), "leg": "return",
                         "section": sec, "sim_lat": lat, "sim_lon": lon, "is_simulated": 1})

pos_sim = pd.DataFrame(sim_rows)
pos_sim.to_csv(BASE + "outputs/runner_positions_sim_1min.csv", index=False)
print(f"runner_positions_sim_1min: {len(pos_sim)} rows, universities={pos_sim['university'].nunique()}")
