# Fabric ノートブック草案：選手位置の1分ごと補間 + 空き度スコア
# 前提：大学別の区間タイムは手元にないため、先頭の通過予想時刻を基準にした再現。
# 記事では「2026年の先頭通過予想を基準にした再現であり、大学ごとの正確な軌跡ではない」と明記する。
# Lakehouseの表：race_results_overall_102, section_winners_102, course_points_102,
#              fixed_camera_102, spots_anaba, crowd_samples
# 出力：runner_positions_1min, spot_pass_windows, emptiness_score

import pandas as pd
from datetime import datetime, timedelta

# 1. 読み込み（Fabricでは lakehouse のパスに置き換える）
# course = spark.read.table("course_points_102").toPandas()
# results = spark.read.table("race_results_overall_102").toPandas()
# winners = spark.read.table("section_winners_102").toPandas()

# 2. 先頭の通過予想時刻を datetime にする
#    course_points_102.csv の leader_forecast_time_2026 は "08:00" 形式。
#    往路は 2026-01-02、復路は 2026-01-03 とする。
#    例：1区 大手町 08:00 → 2026-01-02 08:00、6区 芦ノ湖 08:00 → 2026-01-03 08:00

# 3. 1分ごと補間（直線補間）
#    チェックポイント間を、通過予想時刻の差で割って等速と仮定する。
#    実際は坂や風で速度は変わるため、これは近似であることを注記する。
#    出力列：timestamp, section, checkpoint_from, checkpoint_to,
#            progress_0_to_1, leader_lat, leader_lon
#    ※ 緯度経度は course_points に lat/lon を追加してから計算する（現状TODO）。

# 4. 各スポットの通過時間窓
#    先頭通過時刻を T0 とする。
#    最後尾の通過時刻は、総合最下位（立教大 11:05:58）と優勝（青山学院大 10:37:34）の差
#    28分24秒を目安に、T0 + 28分とする。ただしこれは総合タイムの差であり、
#    区間ごとの差ではないため、目安であることを明記する。
#    出力列：spot_id, section, location, leader_pass_time, last_pass_time_estimate,
#            window_minutes

# 5. 空き度スコア（仮の式。記事に全部書く）
#    score = 0
#    score += min(walk_minutes_from_station, 40) / 40 * 40   # 駅から遠いほど空く（最大40点）
#    score += 20 if 定点カメラなし else 0                    # 定点カメラありは混む（-20点相当）
#    score += 20 if 歩道が広い else 0                        # 歩道の広さ（主観のため記事で根拠を書く）
#    score += 20 * (1 - relative_crowd)                     # 定点サンプルの相対混雑（ある場合のみ）
#    ※ 歩道の広さは現状、穴場記事の記述からの主観評価。定量化できていない点は記事で明記する。

# 6. 混雑の山（crowd_samples から）
#    sample_offset_min = -30, -10, 0, +10, +30 の5点で、
#    counted_people / visible_area_m2 = density を計算する。
#    5点しかないため、山の形は折れ線でつなぐ。ピーク時刻の推定はしない。

# 7. Eventstream / RTI への流し込み
#    runner_positions_1min を1分ごとに Eventstream に流す。
#    Contoso の replay_sensor_to_eventstream.py と同じ考え方で、
#    過去のデータを「いま発生しているデータのように」再生する。
#    Power BI ではタイムスライダーで再生する。
