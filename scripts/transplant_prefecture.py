#!/usr/bin/env python3
"""47都道府県ごとに、スタート地点が県内にあるコース移植の最良配置を探す。

手法は既存の地域探索（data/transplant_method.md）と同じ:
- コース点群435点の形を剛体のまま平行移動・回転（反時計回り正）
- 標高は地形タイル terrarium（AWS Open Data elevation-tiles-prod）を
  ローカルにダウンロードして最近傍サンプリング（ピクセル座標丸め）
- 粗探索: zoom 9、5点に1点（87点）、県内グリッド約5km間隔
  （面積の小さい県は約2.5km間隔）、回転5度刻み
- 県ごとの上位候補を zoom 9・全435点で再評価し、さらに上位を
  zoom 10・全435点で再評価して県ごとの最良を決める
- スコア = MAE + 300 × 海上点割合（海上 = 標高0以下）。小さいほど似ている
- スタート地点が海（標高0以下）の配置は除外
- 折り返し地点・コース全体が県外／海上に出るのは可

都道府県境界: dataofjapan/land の japan.geojson
  https://raw.githubusercontent.com/dataofjapan/land/master/japan.geojson
地名: Nominatim 逆ジオコーディング（zoom 10、1秒1回以下）
"""
import csv
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
from matplotlib.path import Path
from PIL import Image

BASE = os.path.join(os.path.dirname(__file__), "..", "data")
CACHE = "/tmp/terrarium_cache"
GEOJSON_URL = "https://raw.githubusercontent.com/dataofjapan/land/master/japan.geojson"
GEOJSON_PATH = "/tmp/japan_prefectures.geojson"
GEOCODE_CACHE = "/tmp/transplant_prefecture_geocode.json"
os.makedirs(CACHE, exist_ok=True)

# 粗探索用ラスタ（zoom 9）の範囲。スタートは日本国内、コース半径約85.5km。
RASTER_BBOX = (23.0, 46.6, 121.5, 147.2)  # lat_min, lat_max, lon_min, lon_max


def load_course():
    with open(os.path.join(BASE, "course_pointcloud_500m_road.csv"), encoding="utf-8") as f:
        pts = list(csv.DictReader(f))
    lat0, lon0 = float(pts[0]["lat"]), float(pts[0]["lon"])
    rel = np.array(
        [
            (
                (float(p["lon"]) - lon0) * 111.32 * math.cos(math.radians(lat0)),
                (float(p["lat"]) - lat0) * 111.0,
            )
            for p in pts
        ]
    )  # (435, 2) dx, dy [km]
    elev_orig = np.array([float(p["elevation_m"]) for p in pts])
    return pts, rel, elev_orig


def load_prefectures():
    if not os.path.exists(GEOJSON_PATH):
        r = requests.get(GEOJSON_URL, timeout=60)
        r.raise_for_status()
        with open(GEOJSON_PATH, "wb") as f:
            f.write(r.content)
    with open(GEOJSON_PATH, encoding="utf-8") as f:
        data = json.load(f)
    prefs = []
    for feat in sorted(data["features"], key=lambda x: x["properties"]["id"]):
        geom = feat["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        prefs.append(
            {
                "id": feat["properties"]["id"],
                "name": feat["properties"]["nam_ja"],
                "polys": polys,  # list of polygons; polygon = list of rings; ring = [[lon, lat], ...]
            }
        )
    assert len(prefs) == 47
    return prefs


def polygon_area_km2(polys):
    """外環の面積（km2、近似）から内環を引く。グリッド間隔の決定用。"""
    total = 0.0
    for poly in polys:
        for i, ring in enumerate(poly):
            arr = np.asarray(ring, dtype=np.float64)
            if len(arr) < 3:
                continue
            lat_c = arr[:, 1].mean()
            x = arr[:, 0] * 111.32 * math.cos(math.radians(lat_c))
            y = arr[:, 1] * 111.0
            area = abs(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)) / 2.0
            total += area if i == 0 else -area
    return total


def grid_starts(pref):
    """県内グリッド点（lat, lon）を返す。"""
    all_coords = np.concatenate(
        [np.asarray(ring, dtype=np.float64) for poly in pref["polys"] for ring in poly]
    )
    lon_min, lat_min = all_coords.min(axis=0)
    lon_max, lat_max = all_coords.max(axis=0)
    area = polygon_area_km2(pref["polys"])
    spacing_km = 2.5 if area < 2500 else 5.0
    lat_step = spacing_km / 111.0
    center_lat = (lat_min + lat_max) / 2.0
    lon_step = spacing_km / (111.32 * math.cos(math.radians(center_lat)))
    lats = np.arange(math.floor(lat_min / lat_step) * lat_step, lat_max + 1e-9, lat_step)
    lons = np.arange(math.floor(lon_min / lon_step) * lon_step, lon_max + 1e-9, lon_step)
    lon_grid, lat_grid = np.meshgrid(lons, lats)
    points = np.column_stack([lon_grid.ravel(), lat_grid.ravel()])  # (lon, lat)
    inside = np.zeros(len(points), dtype=bool)
    for poly in pref["polys"]:
        outer = np.asarray(poly[0], dtype=np.float64)
        mask = (
            (points[:, 0] >= outer[:, 0].min())
            & (points[:, 0] <= outer[:, 0].max())
            & (points[:, 1] >= outer[:, 1].min())
            & (points[:, 1] <= outer[:, 1].max())
        )
        if not mask.any():
            continue
        cand = points[mask]
        hit = Path(outer).contains_points(cand)
        for hole in poly[1:]:
            hit &= ~Path(np.asarray(hole, dtype=np.float64)).contains_points(cand)
        idx = np.where(mask)[0][hit]
        inside[idx] = True
    starts = points[inside][:, ::-1]  # (lat, lon)
    return starts, spacing_km, area


def point_in_prefecture(pref, lat, lon):
    """最終候補の厳密な県内判定（境界上は内側扱い）。"""
    pt = np.array([[lon, lat]])
    for poly in pref["polys"]:
        outer = np.asarray(poly[0], dtype=np.float64)
        if not (
            outer[:, 0].min() <= lon <= outer[:, 0].max()
            and outer[:, 1].min() <= lat <= outer[:, 1].max()
        ):
            continue
        if not Path(outer).contains_points(pt, radius=1e-9)[0]:
            continue
        if any(
            Path(np.asarray(hole, dtype=np.float64)).contains_points(pt)[0]
            for hole in poly[1:]
        ):
            continue
        return True
    return False


# --- 地形タイル ---

def tile_path(z, tx, ty):
    return f"{CACHE}/{z}_{tx}_{ty}.png"


def download_tile(args):
    z, tx, ty = args
    path = tile_path(z, tx, ty)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return args
    url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png"
    for attempt in range(3):
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            with open(path, "wb") as f:
                f.write(r.content)
            return args
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def download_tiles(tile_list):
    missing = [t for t in tile_list if not os.path.exists(tile_path(*t))]
    if missing:
        print(f"  downloading {len(missing)} tiles (zoom {missing[0][0]})...", flush=True)
        with ThreadPoolExecutor(max_workers=24) as ex:
            list(ex.map(download_tile, missing))


def load_tile_array(z, tx, ty):
    img = np.asarray(Image.open(tile_path(z, tx, ty)).convert("RGB")).astype(np.float64)
    return img[:, :, 0] * 256 + img[:, :, 1] + img[:, :, 2] / 256 - 32768


def pixel_coords(lat, lon, z):
    """terrarium 最近傍サンプリング用のピクセル座標（丸め）。lat/lon は配列可。"""
    n = 2**z * 256
    xf = (lon + 180.0) / 360.0 * n
    latr = np.radians(lat)
    yf = (1.0 - np.log(np.tan(latr) + 1.0 / np.cos(latr)) / np.pi) / 2.0 * n
    return np.floor(xf + 0.5).astype(np.int64), np.floor(yf + 0.5).astype(np.int64)


class Raster:
    """zoom 9 タイルを1枚のラスタに組み立てて高速サンプリングする。"""

    def __init__(self, z, bbox):
        self.z = z
        lat_min, lat_max, lon_min, lon_max = bbox
        n = 2**z
        tx0 = int((lon_min + 180) / 360 * n)
        tx1 = int((lon_max + 180) / 360 * n)

        def tile_y(lat):
            r = math.radians(lat)
            return int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * n)

        ty0, ty1 = tile_y(lat_max), tile_y(lat_min)
        self.tx0, self.ty0 = tx0, ty0
        tiles = [(z, tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)]
        download_tiles(tiles)
        self.arr = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256), dtype=np.float32)
        for z_, tx, ty in tiles:
            self.arr[
                (ty - ty0) * 256 : (ty - ty0 + 1) * 256,
                (tx - tx0) * 256 : (tx - tx0 + 1) * 256,
            ] = load_tile_array(z_, tx, ty)
        print(f"  raster zoom {z}: {self.arr.shape}, tiles {len(tiles)}", flush=True)

    def sample(self, lat, lon):
        px, py = pixel_coords(lat, lon, self.z)
        ix = np.clip(px - self.tx0 * 256, 0, self.arr.shape[1] - 1)
        iy = np.clip(py - self.ty0 * 256, 0, self.arr.shape[0] - 1)
        return self.arr[iy, ix].astype(np.float64)


def sample_zoom10(lat, lon):
    """任意の点群（1次元配列）を zoom 10 タイルでサンプリングする。"""
    z = 10
    px, py = pixel_coords(lat, lon, z)
    tx, ty = px // 256, py // 256
    uniq = sorted(set(zip(tx.tolist(), ty.tolist())))
    download_tiles([(z, a, b) for a, b in uniq])
    out = np.empty(len(lat), dtype=np.float64)
    for a, b in uniq:
        mask = (tx == a) & (ty == b)
        arr = load_tile_array(z, a, b)
        out[mask] = arr[py[mask] - b * 256, px[mask] - a * 256]
    return out


def transplant_latlon(start_lat, start_lon, rel, rotation_deg):
    """rel (M,2) dx,dy[km] を回転・平行移動して (lat, lon) 配列を返す。
    start_lat/start_lon はスカラーまたは (N,1) 配列。"""
    th = math.radians(rotation_deg)
    rx = rel[:, 0] * math.cos(th) - rel[:, 1] * math.sin(th)
    ry = rel[:, 0] * math.sin(th) + rel[:, 1] * math.cos(th)
    lat = start_lat + ry / 111.0
    lon = start_lon + rx / (111.32 * np.cos(np.radians(start_lat)))
    return lat, lon


def score_from_elev(elev, elev_orig):
    """elev: (..., M)、elev_orig: (M,) -> mae, rmse, sea, score（先行次元を保持）"""
    diff = elev - elev_orig
    mae = np.mean(np.abs(diff), axis=-1)
    rmse = np.sqrt(np.mean(diff**2, axis=-1))
    sea = np.sum(elev <= 0, axis=-1)
    score = mae + 300.0 * sea / elev.shape[-1]
    return mae, rmse, sea, score


def main():
    pts, rel, elev_orig = load_course()
    prefs = load_prefectures()
    print("building prefecture grids...", flush=True)
    starts_all = []  # (pref_index, lat, lon)
    for i, pref in enumerate(prefs):
        starts, spacing, area = grid_starts(pref)
        pref["spacing_km"] = spacing
        pref["area_km2"] = area
        pref["n_starts"] = len(starts)
        for lat, lon in starts:
            starts_all.append((i, lat, lon))
        print(f"  {pref['name']}: area~{area:.0f}km2 spacing={spacing}km starts={len(starts)}")
    pref_idx = np.array([s[0] for s in starts_all])
    start_lat = np.array([s[1] for s in starts_all])
    start_lon = np.array([s[2] for s in starts_all])
    print(f"total starts: {len(starts_all)}", flush=True)

    raster = Raster(9, RASTER_BBOX)
    start_elev = raster.sample(start_lat, start_lon)
    land = start_elev > 0
    print(f"land starts: {land.sum()} / {len(land)}", flush=True)

    # 粗探索: 87点 × 回転72通り
    coarse_idx = np.arange(0, 435, 5)
    rel_coarse = rel[coarse_idx]
    elev_coarse = elev_orig[coarse_idx]
    rotations = list(range(0, 360, 5))
    scores = np.full((len(rotations), len(starts_all)), np.inf, dtype=np.float32)
    for ri, rot in enumerate(rotations):
        for lo in range(0, len(starts_all), 4000):
            hi = min(lo + 4000, len(starts_all))
            lat, lon = transplant_latlon(
                start_lat[lo:hi, None], start_lon[lo:hi, None], rel_coarse, rot
            )
            elev = raster.sample(lat, lon)
            _, _, _, sc = score_from_elev(elev, elev_coarse)
            scores[ri, lo:hi] = sc
        if ri % 12 == 0:
            print(f"  coarse rotation {rot} done", flush=True)
    scores[:, ~land] = np.inf

    # 県ごとに上位200候補 -> zoom9 全435点 -> 上位50 -> zoom10 全435点
    candidates = []  # dict per placement to re-evaluate at zoom10
    for i, pref in enumerate(prefs):
        mask = pref_idx == i
        sub = scores[:, mask]
        flat = np.argsort(sub, axis=None)[:200]
        start_rows = np.where(mask)[0]
        cand = []
        for f in flat:
            ri, si = divmod(int(f), sub.shape[1])
            if not np.isfinite(sub[ri, si]):
                continue
            cand.append((start_rows[si], rotations[ri]))
        # zoom9 全435点で再評価
        rescored = []
        for srow, rot in cand:
            lat, lon = transplant_latlon(start_lat[srow], start_lon[srow], rel, rot)
            elev = raster.sample(lat, lon)
            mae, rmse, sea, sc = score_from_elev(elev, elev_orig)
            rescored.append((float(sc), srow, rot))
        rescored.sort()
        for sc, srow, rot in rescored[:50]:
            candidates.append(
                {"pref": i, "start_row": int(srow), "rotation": rot, "score_z9": sc}
            )
        print(f"  {pref['name']}: coarse top score(z9 full)={rescored[0][0]:.1f}", flush=True)

    # zoom10 全435点で最終評価（全候補まとめてタイル取得）
    print(f"final zoom10 evaluation: {len(candidates)} placements", flush=True)
    all_lat, all_lon = [], []
    for c in candidates:
        lat, lon = transplant_latlon(
            start_lat[c["start_row"]], start_lon[c["start_row"]], rel, c["rotation"]
        )
        c["lat"], c["lon"] = lat, lon
        all_lat.append(lat)
        all_lon.append(lon)
    all_elev = sample_zoom10(np.concatenate(all_lat), np.concatenate(all_lon))
    for k, c in enumerate(candidates):
        elev = all_elev[k * 435 : (k + 1) * 435]
        # 既存点群ファイルと同じく小数第1位に丸めてから指標を計算する
        elev_r = np.round(elev, 1)
        mae, rmse, sea, sc = score_from_elev(elev_r, elev_orig)
        c.update(
            elev=elev_r,
            mae=float(mae),
            rmse=float(rmse),
            sea=int(sea),
            score=float(sc),
            max_elev=float(elev_r.max()),
            start_lat=float(start_lat[c["start_row"]]),
            start_lon=float(start_lon[c["start_row"]]),
        )

    # 県ごとに最良（スコア最小）。スタートが厳密に県内であることを確認する。
    best = {}
    for i, pref in enumerate(prefs):
        cands = sorted(
            [c for c in candidates if c["pref"] == i], key=lambda c: c["score"]
        )
        for c in cands:
            if c["elev"][0] <= 0:
                continue  # スタートが海
            if point_in_prefecture(pref, c["start_lat"], c["start_lon"]):
                best[i] = c
                break
        else:
            raise RuntimeError(f"no valid candidate for {pref['name']}")
        c = best[i]
        print(
            f"{pref['name']}: start=({c['start_lat']:.4f},{c['start_lon']:.4f}) "
            f"rot={c['rotation']} MAE={c['mae']:.1f} RMSE={c['rmse']:.1f} "
            f"sea={c['sea']} score={c['score']:.1f} max={c['max_elev']:.0f}m",
            flush=True,
        )

    # 逆ジオコーディング（スタート・折り返し=point_id 215）
    geocode = {}
    if os.path.exists(GEOCODE_CACHE):
        with open(GEOCODE_CACHE, encoding="utf-8") as f:
            geocode = json.load(f)

    def reverse(lat, lon):
        key = f"{lat:.6f},{lon:.6f}"
        if key in geocode:
            return geocode[key]
        r = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"lat": lat, "lon": lon, "format": "jsonv2", "zoom": 10,
                    "accept-language": "ja"},
            headers={"User-Agent": "hakone-fabric-contest-transplant/1.0"},
            timeout=30,
        )
        r.raise_for_status()
        time.sleep(1.1)
        data = r.json()
        addr = data.get("address", {})
        state = addr.get("state") or addr.get("province", "")
        city = (
            addr.get("city")
            or addr.get("town")
            or addr.get("village")
            or addr.get("county")
            or addr.get("suburb")
            or ""
        )
        country = addr.get("country", "")
        if not state:
            # 特別区など address に都道府県が無い場合は display_name から拾う
            parts = [p.strip() for p in data.get("display_name", "").split(",")]
            if len(parts) >= 3 and parts[-1] == "日本":
                state = parts[-2]
                country = country or "日本"
        if country and country != "日本":
            place = f"{country} {state} {city}".strip()
        elif state:
            place = f"日本 {state} {city}".strip()
        else:
            place = data.get("display_name", "海上").split(",")[0].strip() or "海上"
        geocode[key] = place
        with open(GEOCODE_CACHE, "w", encoding="utf-8") as f:
            json.dump(geocode, f, ensure_ascii=False)
        return place

    turn_idx = 214  # point_id 215, distance 107000m（芦ノ湖折り返し）
    cand_rows, point_rows = [], []
    for i, pref in enumerate(prefs):
        c = best[i]
        start_place = reverse(c["start_lat"], c["start_lon"])
        turn_place = reverse(float(c["lat"][turn_idx]), float(c["lon"][turn_idx]))
        cand_rows.append(
            {
                "prefecture": pref["name"],
                "start_lat": round(c["start_lat"], 6),
                "start_lon": round(c["start_lon"], 6),
                "start_place": start_place,
                "turnaround_place": turn_place,
                "rotation_deg": c["rotation"],
                "mae_m": round(c["mae"], 1),
                "rmse_m": round(c["rmse"], 1),
                "sea_points": c["sea"],
                "max_elevation_m": round(c["max_elev"], 1),
            }
        )
        for j, p in enumerate(pts):
            point_rows.append(
                {
                    "prefecture": pref["name"],
                    "point_id": p["point_id"],
                    "section": p["section"],
                    "distance_from_start_m": p["distance_from_start_m"],
                    "lat": round(float(c["lat"][j]), 6),
                    "lon": round(float(c["lon"][j]), 6),
                    "elevation_original_m": float(p["elevation_m"]),
                    "elevation_transplanted_m": float(c["elev"][j]),
                }
            )
        print(f"  geocoded {pref['name']}: {start_place} -> {turn_place}", flush=True)

    cand_path = os.path.join(BASE, "transplant_prefecture_candidates.csv")
    with open(cand_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(cand_rows[0].keys()))
        w.writeheader()
        w.writerows(cand_rows)
    pts_path = os.path.join(BASE, "transplant_prefecture_points.csv")
    with open(pts_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(point_rows[0].keys()))
        w.writeheader()
        w.writerows(point_rows)
    print(f"wrote {cand_path}: {len(cand_rows)} rows")
    print(f"wrote {pts_path}: {len(point_rows)} rows")

    # 報告用サマリーを標準出力に
    ranked = sorted(cand_rows, key=lambda r: r["mae_m"])
    print("\nMAE上位10県:")
    for r in ranked[:10]:
        print(f"  {r['prefecture']} MAE={r['mae_m']} sea={r['sea_points']} "
              f"max={r['max_elevation_m']} {r['start_place']} -> {r['turnaround_place']}")
    print("MAE下位5県:")
    for r in ranked[-5:]:
        print(f"  {r['prefecture']} MAE={r['mae_m']} sea={r['sea_points']} "
              f"max={r['max_elevation_m']} {r['start_place']} -> {r['turnaround_place']}")
    print("関西6府県:")
    for name in ["滋賀県", "京都府", "大阪府", "兵庫県", "奈良県", "和歌山県"]:
        r = next(x for x in cand_rows if x["prefecture"] == name)
        print(f"  {name} MAE={r['mae_m']} RMSE={r['rmse_m']} sea={r['sea_points']} "
              f"max={r['max_elevation_m']} rot={r['rotation_deg']} "
              f"{r['start_place']} -> {r['turnaround_place']}")


if __name__ == "__main__":
    main()
