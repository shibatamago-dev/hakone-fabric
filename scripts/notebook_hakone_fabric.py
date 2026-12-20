# Fabric ノートブック用（Spark版）: hakone_lakehouse の Files にあるCSVを読み、出力テーブルを作る
# 使い方：Fabricで新しいノートブックを作り、このファイルの中身をセルに貼って実行する
# 前提：ノートブックの既定のLakehouseを hakone_lakehouse にする
# 出力テーブル：runner_positions_1min、crowd_relative、emptiness_score
# 注意：先頭位置は通過予想時刻からの直線補間による再現。大学ごとの正確な軌跡ではない
#       緯度経度がないチェックポイントは補間しない。10区鶴見→大手町ゴールは緯度経度がないため、補間は12:13鶴見で終わる

from pyspark.sql import functions as F
from pyspark.sql.types import TimestampType
import math

# 1. 読み込み（Files直下のCSV）
# inferSchemaをTrueにすると "08:00" がタイムスタンプとして読まれ、時刻変換で失敗するため、文字列として読む
course = spark.read.option("header", True).option("inferSchema", False).csv("Files/course_points_102.csv")
crowd = spark.read.option("header", True).option("inferSchema", False).csv("Files/crowd_samples_redo_102.csv")
spots = spark.read.option("header", True).option("inferSchema", False).csv("Files/spots_anaba.csv")

# 2. 先頭位置の1分ごと補間（pandasで計算し、Sparkテーブルとして保存する）
course_pd = course.toPandas()
crowd_pd = crowd.toPandas()
spots_pd = spots.toPandas()

import pandas as pd
from datetime import datetime, timedelta

# 文字列として読んだため、数値列を数値に変換する
for c in ["section", "latitude", "longitude"]:
    course_pd[c] = pd.to_numeric(course_pd[c], errors="coerce")
for c in ["section", "max_count_low", "max_count_high"]:
    crowd_pd[c] = pd.to_numeric(crowd_pd[c], errors="coerce")
for c in ["walk_minutes_from_station", "walk_km_from_station", "latitude", "longitude"]:
    spots_pd[c] = pd.to_numeric(spots_pd[c], errors="coerce")
# leader_forecast_time_2026 は "08:00" の文字列のまま使う。万一タイムスタンプ型で読まれていたら時刻だけ取り出す
course_pd["leader_forecast_time_2026"] = course_pd["leader_forecast_time_2026"].astype(str).str[-5:]

pts = course_pd.dropna(subset=["latitude", "longitude", "leader_forecast_time_2026"]).copy()
pts["date"] = pts["section"].apply(lambda s: "2026-01-02" if int(s) <= 5 else "2026-01-03")
pts["dt"] = [datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M") for d, t in zip(pts["date"], pts["leader_forecast_time_2026"])]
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
        rows.append({"timestamp": a["dt"] + timedelta(minutes=m), "section": int(a["section"]),
                     "checkpoint_from": a["checkpoint"], "checkpoint_to": b["checkpoint"],
                     "progress_0_to_1": round(f, 4),
                     "leader_lat": round(float(a["latitude"]) + f * (float(b["latitude"]) - float(a["latitude"])), 6),
                     "leader_lon": round(float(a["longitude"]) + f * (float(b["longitude"]) - float(a["longitude"])), 6)})
last = pts.iloc[-1]
rows.append({"timestamp": last["dt"], "section": int(last["section"]), "checkpoint_from": last["checkpoint"],
             "checkpoint_to": "", "progress_0_to_1": 1.0,
             "leader_lat": float(last["latitude"]), "leader_lon": float(last["longitude"])})
pos_pd = pd.DataFrame(rows)

# 3. 相対混雑
crowd_pd["max_mid"] = (crowd_pd["max_count_low"] + crowd_pd["max_count_high"]) / 2
crowd_pd["relative_crowd"] = (crowd_pd["max_mid"] / crowd_pd["max_mid"].max()).round(3)
crowd_pd["emptiness_0_to_100"] = (100 * (1 - crowd_pd["relative_crowd"])).round(1)
crowd_out = crowd_pd[["section", "location", "max_frame_timestamp", "max_count_low", "max_count_high",
                      "max_mid", "relative_crowd", "emptiness_0_to_100", "runner_in_max_frame"]]

# 4. 穴場の空き度（徒歩40分で60点＋定点カメラなし40点。徒歩時間が空欄のスポットは未算出）
spots_pd["walk_score"] = (spots_pd["walk_minutes_from_station"].clip(upper=40) / 40 * 60).round(1)
spots_pd["emptiness_score"] = (spots_pd["walk_score"] + 40).round(1)
spots_out = spots_pd[["spot_id", "area", "section", "nearest_station", "walk_minutes_from_station",
                      "walk_km_from_station", "walk_score", "emptiness_score", "latitude", "longitude"]]

# 5. テーブルとして保存
# 既存テーブルはLoad to Tablesで作られたため section 列などが文字列型。overwriteだけではDeltaが型をマージできず失敗するため、先に削除して作り直す
for _t in ["runner_positions_1min", "crowd_relative", "emptiness_score"]:
    spark.sql(f"DROP TABLE IF EXISTS {_t}")
spark.createDataFrame(pos_pd).write.mode("overwrite").saveAsTable("runner_positions_1min")
spark.createDataFrame(crowd_out).write.mode("overwrite").saveAsTable("crowd_relative")
spark.createDataFrame(spots_out).write.mode("overwrite").saveAsTable("emptiness_score")

print(f"runner_positions_1min: {len(pos_pd)} rows")
print(crowd_out.to_string(index=False))
print(spots_out.to_string(index=False))
