# Fabric ノートブック：箱根駅伝102回 — CSVをテーブル化 + 先頭位置の1分ごと補間 + 混雑・空き度
# 前提（記事にも明記する）：
# - 大学別の区間タイムは手元にないため、先頭の通過予想時刻を基準にした再現。大学ごとの正確な軌跡ではない
# - course_points_102.csv の leader_forecast_time_2026 は通過予想。1-5区は2026-01-02、6-10区は2026-01-03
# - 緯度経度がないチェックポイントは補間しない（推測で補わない）。緯度経度がある区間だけ直線補間する
# - 混雑は crowd_samples_redo_102.csv の広角フレーム最大値（目視の範囲）の中央値。画角内の相対値で、絶対数ではない
# - 最後尾の通過時刻の目安：総合最下位（立教大 11:05:58）と優勝（青山学院大 10:37:34）の差 28分24秒を T0+28分とする。区間ごとの差ではないため目安
# Fabricでの使い方：Lakehouse hakone_lakehouse の Files にあるCSVを spark.read.csv で読み、最後に saveAsTable する
# ローカルでの検証：python notebook_hakone.py --data ../data --out ../data/outputs

import argparse
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd


def parse_hm(s):
    return datetime.strptime(str(s).strip(), "%H:%M")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="../data")
    ap.add_argument("--out", default="../data/outputs")
    args = ap.parse_args()
    data = Path(args.data)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    course = pd.read_csv(data / "course_points_102.csv")
    crowd = pd.read_csv(data / "crowd_samples_redo_102.csv")
    spots = pd.read_csv(data / "spots_anaba.csv")
    results = pd.read_csv(data / "race_results_overall_102.csv")

    # --- 1. 先頭位置の1分ごと補間 ---
    # ファイルの並び順がレースの進行順。緯度経度と通過予想時刻がある行だけ使う
    pts = course.dropna(subset=["latitude", "longitude", "leader_forecast_time_2026"]).copy()
    pts["date"] = pts["section"].apply(lambda s: "2026-01-02" if int(s) <= 5 else "2026-01-03")
    pts["dt"] = [datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M")
                 for d, t in zip(pts["date"], pts["leader_forecast_time_2026"])]
    pts = pts.sort_values("dt").reset_index(drop=True)

    rows = []
    for i in range(len(pts) - 1):
        a, b = pts.iloc[i], pts.iloc[i + 1]
        minutes = int((b["dt"] - a["dt"]).total_seconds() // 60)
        if minutes <= 0:
            continue
        # 往路ゴール（1/2 13:20芦ノ湖）から復路スタート（1/3 08:00芦ノ湖）への夜間の飛びは補間しない。
        # そのまま補間すると芦ノ湖で1100分も止まった行ができてしまう（2026-12-05に発覚したバグ）
        if a["dt"].date() != b["dt"].date():
            minutes = 1
        for m in range(minutes):
            f = m / minutes
            rows.append({
                "timestamp": a["dt"] + timedelta(minutes=m),
                "section": int(a["section"]),
                "checkpoint_from": a["checkpoint"],
                "checkpoint_to": b["checkpoint"],
                "progress_0_to_1": round(f, 4),
                "leader_lat": round(float(a["latitude"]) + f * (float(b["latitude"]) - float(a["latitude"])), 6),
                "leader_lon": round(float(a["longitude"]) + f * (float(b["longitude"]) - float(a["longitude"])), 6),
            })
    # 最後のチェックポイントの時刻も1行入れる
    last = pts.iloc[-1]
    rows.append({"timestamp": last["dt"], "section": int(last["section"]),
                 "checkpoint_from": last["checkpoint"], "checkpoint_to": "",
                 "progress_0_to_1": 1.0, "leader_lat": float(last["latitude"]),
                 "leader_lon": float(last["longitude"])})
    pos = pd.DataFrame(rows)
    pos.to_csv(out / "runner_positions_1min.csv", index=False)
    print(f"runner_positions_1min: {len(pos)} rows, {pos['timestamp'].min()} to {pos['timestamp'].max()}, checkpoints used {len(pts)}/{len(course)}")

    # --- 2. 定点カメラの相対混雑 ---
    crowd["max_mid"] = (crowd["max_count_low"] + crowd["max_count_high"]) / 2
    max_mid = crowd["max_mid"].max()  # 120
    crowd["relative_crowd"] = (crowd["max_mid"] / max_mid).round(3)
    crowd["emptiness_0_to_100"] = (100 * (1 - crowd["relative_crowd"])).round(1)
    crowd_out = crowd[["section", "location", "max_frame_timestamp", "max_count_low",
                       "max_count_high", "max_mid", "relative_crowd", "emptiness_0_to_100",
                       "runner_in_max_frame"]]
    crowd_out.to_csv(out / "crowd_relative.csv", index=False)
    print(crowd_out.to_string(index=False))

    # --- 3. 穴場の空き度スコア ---
    # score = 駅からの徒歩（40分で満点の60点）+ 定点カメラなし40点。歩道の広さは主観のため入れない
    s = spots.copy()
    # 徒歩時間が空欄のスポット（大磯・国府津）はスコアを算出しない。推測で補わない
    s["walk_score"] = (s["walk_minutes_from_station"].clip(upper=40) / 40 * 60).round(1)
    s["emptiness_score"] = (s["walk_score"] + 40).round(1)
    s_out = s[["spot_id", "area", "section", "nearest_station", "walk_minutes_from_station",
               "walk_km_from_station", "walk_score", "emptiness_score", "latitude", "longitude"]]
    s_out.to_csv(out / "emptiness_score.csv", index=False)
    print(s_out.to_string(index=False))

    # --- 4. 先頭通過時間窓（定点カメラ地点の目安） ---
    # 定点カメラ地点の先頭通過時刻は course_points に直接ないため、ここでは
    # 同じ区間の中継所の通過予想時刻を区間の目安として出さない。代わりに
    # 混雑サンプルの区間と、総合タイム差28分24秒からの最後尾目安だけを記録する
    print("last-place gap: 28m24s (Rikkyo 11:05:58 - Aoyama 10:37:34)")
    print(f"outputs written to {out.resolve()}")


if __name__ == "__main__":
    main()
