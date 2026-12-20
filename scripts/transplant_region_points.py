#!/usr/bin/env python3
"""地域最良配置の移植点群をまとめて生成する。

transplant_candidates.csv の地域最良（is_region_best=1）12地域と、
関西追加探索の大阪市東部・関西最良・大阪駅スタートの配置について、
コース点群435点を移植し、標高を地形タイル（terrarium, zoom 10,
最近傍・ピクセル座標丸め）でサンプリングして
data/transplant_region_points.csv にまとめる。

変換式は既存の transplant_best_points.csv 等と一致することを確認済み:
- 相対座標: dy=(lat-lat0)*111.0, dx=(lon-lon0)*111.32*cos(lat0) [km]
- 回転: 反時計回り正
- 逆変換: lat=start_lat+ry/111.0, lon=start_lon+rx/(111.32*cos(start_lat))
"""
import csv
import math
import os

import numpy as np
import requests
from PIL import Image

BASE = os.path.join(os.path.dirname(__file__), "..", "data")
CACHE = "/tmp/terrarium_cache"
Z = 10
os.makedirs(CACHE, exist_ok=True)

_tiles = {}


def tile(tx, ty):
    if (tx, ty) not in _tiles:
        path = f"{CACHE}/{Z}_{tx}_{ty}.png"
        if not os.path.exists(path):
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{Z}/{tx}/{ty}.png"
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            with open(path, "wb") as f:
                f.write(r.content)
        img = np.asarray(Image.open(path).convert("RGB")).astype(np.float64)
        _tiles[(tx, ty)] = img[:, :, 0] * 256 + img[:, :, 1] + img[:, :, 2] / 256 - 32768
    return _tiles[(tx, ty)]


def elevation(lat, lon):
    """terrarium zoom 10、最近傍（ピクセル座標を丸める）。"""
    n = 2**Z * 256
    xf = (lon + 180) / 360 * n
    latr = math.radians(lat)
    yf = (1 - math.log(math.tan(latr) + 1 / math.cos(latr)) / math.pi) / 2 * n
    px, py = math.floor(xf + 0.5), math.floor(yf + 0.5)
    tx, ty = px // 256, py // 256
    return tile(tx, ty)[py - ty * 256, px - tx * 256]


def load_course():
    with open(os.path.join(BASE, "course_pointcloud_500m_road.csv"), encoding="utf-8") as f:
        pts = list(csv.DictReader(f))
    lat0, lon0 = float(pts[0]["lat"]), float(pts[0]["lon"])
    rel = []
    for p in pts:
        dy = (float(p["lat"]) - lat0) * 111.0
        dx = (float(p["lon"]) - lon0) * 111.32 * math.cos(math.radians(lat0))
        rel.append((dx, dy))
    return pts, rel


def transplant(pts, rel, start_lat, start_lon, rotation_deg):
    th = math.radians(rotation_deg)
    cos_back = math.cos(math.radians(start_lat))
    rows = []
    for p, (dx, dy) in zip(pts, rel):
        rx = dx * math.cos(th) - dy * math.sin(th)
        ry = dx * math.sin(th) + dy * math.cos(th)
        lat = start_lat + ry / 111.0
        lon = start_lon + rx / (111.32 * cos_back)
        rows.append(
            {
                "point_id": p["point_id"],
                "section": p["section"],
                "distance_from_start_m": p["distance_from_start_m"],
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "elevation_original_m": float(p["elevation_m"]),
                "elevation_transplanted_m": round(float(elevation(lat, lon)), 1),
            }
        )
    return rows


def placements():
    """(region名, start_lat, start_lon, rotation_deg, 既存CSVのMAE, 海上点数)"""
    out = []
    with open(os.path.join(BASE, "transplant_candidates.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["is_region_best"] == "1":
                out.append(
                    (
                        r["region"],
                        float(r["start_lat"]),
                        float(r["start_lon"]),
                        float(r["rotation_deg"]),
                        float(r["mae_m"]),
                        int(r["sea_points"]),
                    )
                )
    # 関西追加探索の3配置（transplant_kansai_candidates.csv の値）
    with open(os.path.join(BASE, "transplant_kansai_candidates.csv"), encoding="utf-8") as f:
        kansai = list(csv.DictReader(f))

    def find(start_lat, start_lon, rotation):
        for r in kansai:
            if (
                abs(float(r["start_lat"]) - start_lat) < 1e-9
                and abs(float(r["start_lon"]) - start_lon) < 1e-9
                and float(r["rotation_deg"]) == rotation
            ):
                return float(r["mae_m"]), int(r["sea_points"])
        raise ValueError((start_lat, start_lon, rotation))

    # 関西追加探索の3配置（MAE・海上点数は transplant_kansai_candidates.csv の値。
    # 関西最良・大阪駅スタートのスタート座標は既存点群ファイルの先頭点の
    # 精密な値を用い、既存点群と一致させる）
    extras = [
        # (region名, 使用するstart_lat, start_lon, rotation, candidates照合用lat, lon)
        ("大阪市東部", 34.7024, 135.5505, 175, 34.7024, 135.5505),
        ("関西最良（京都市右京区北部）", 35.017715, 135.659801, 55, 35.0177, 135.6598),
        ("大阪駅スタート", 34.7024, 135.4959, 170, 34.7025, 135.4962),
    ]
    for name, la, lo, rot, cla, clo in extras:
        mae, sea = find(cla, clo, rot)
        out.append((name, la, lo, rot, mae, sea))
    return out


def main():
    pts, rel = load_course()
    all_rows = []
    for region, la, lo, rot, mae_ref, sea_ref in placements():
        rows = transplant(pts, rel, la, lo, rot)
        mae = float(
            np.mean(
                [abs(r["elevation_transplanted_m"] - r["elevation_original_m"]) for r in rows]
            )
        )
        sea = sum(1 for r in rows if r["elevation_transplanted_m"] <= 0)
        print(
            f"{region}: start=({la},{lo}) rot={rot} MAE={mae:.1f} (既存 {mae_ref}) "
            f"海上={sea} (既存 {sea_ref})"
        )
        for r in rows:
            all_rows.append({"region": region, **r})

    out_path = os.path.join(BASE, "transplant_region_points.csv")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "region",
                "point_id",
                "section",
                "distance_from_start_m",
                "lat",
                "lon",
                "elevation_original_m",
                "elevation_transplanted_m",
            ],
        )
        w.writeheader()
        w.writerows(all_rows)
    print(f"wrote {out_path}: {len(all_rows)} rows")


if __name__ == "__main__":
    main()
