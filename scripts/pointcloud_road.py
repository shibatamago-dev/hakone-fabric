import pandas as pd, math, urllib.request, urllib.parse, json, time
from datetime import datetime, timedelta

course = pd.read_csv("workspace/hakone-fabric-contest/data/course_points_102.csv")
pts = course.dropna(subset=["latitude","longitude","leader_forecast_time_2026"]).copy()
pts["date"] = pts["section"].apply(lambda s: "2026-01-02" if int(s) <= 5 else "2026-01-03")
pts["dt"] = [datetime.strptime(f"{d} {t}", "%Y-%m-%d %H:%M") for d,t in zip(pts["date"], pts["leader_forecast_time_2026"])]
pts = pts.reset_index(drop=True)
start = pts.iloc[0]
goal = {"checkpoint":"大手町ゴール","section":10,"latitude":start["latitude"],"longitude":start["longitude"],
        "dt":datetime(2026,1,3,13,19)}
OFFICIAL={1:21300,2:23100,3:21400,4:20900,5:20800,6:20800,7:21300,8:21400,9:23100,10:23000}

def route(base, lat1, lon1, lat2, lon2):
    url = f"{base}/route/v1/driving/{lon1},{lat1};{lon2},{lat2}?overview=full&geometries=geojson"
    req = urllib.request.Request(url, headers={"User-Agent":"hakone-fabric-contest/1.0 (research)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.load(r)
    if j.get("code") != "Ok" or not j.get("routes"):
        raise RuntimeError(f"OSRM {j.get('code')}")
    rt = j["routes"][0]
    return rt["distance"], rt["geometry"]["coordinates"]

FOOT="https://routing.openstreetmap.de/routed-foot"
CAR="https://router.project-osrm.org"
def hav_m(a,b,c,d):
    R=6371000; p1,p2=math.radians(a),math.radians(c)
    dp=math.radians(c-a); dl=math.radians(d-b)
    x=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(x))

segs = []
for i in range(len(pts)-1):
    a,b = pts.iloc[i], pts.iloc[i+1]
    if a["dt"].date() != b["dt"].date():
        continue
    segs.append((a,b))
segs.append((pts.iloc[-1], goal))

# via points to force the course road on long legs (7区 only: force Route 1 via 国府津・大磯)
VIA = {
 30: [(35.2808335,139.2129307),(35.3040663,139.2801851)],  # 7区 小田原->平塚 via 国府津駅前・大磯警察署前
}

all_coords = []  # (lat, lon, section, seg_road_dist, frac_along_section_road, seg_dt_start, seg_mins)
sec_road = {}
for si,(a,b) in enumerate(segs):
    lat1,lon1 = float(a["latitude"]),float(a["longitude"])
    lat2,lon2 = float(b["latitude"]),float(b["longitude"])
    if hav_m(lat1,lon1,lat2,lon2) < 1:
        continue
    sec = int(a["section"])
    base = CAR if sec in (5,6) else FOOT
    profile = "car" if sec in (5,6) else "foot"
    mins = (b["dt"]-a["dt"]).total_seconds()/60
    # chain via points
    chain = [(lat1,lon1)] + VIA.get(si,[]) + [(lat2,lon2)]
    seg_coords = []
    seg_dist = 0.0
    for k in range(len(chain)-1):
        (la,lo),(lb,lob) = chain[k], chain[k+1]
        try:
            d, coords = route(base, la,lo,lb,lob)
        except Exception as e:
            print(f"seg {si} hop {k} FAILED {e}")
            d = hav_m(la,lo,lb,lob); coords=[[lo,la],[lob,lb]]
        seg_dist += d
        seg_coords.extend(coords[:-1] if k < len(chain)-2 else coords)
        time.sleep(0.8)
    print(f"seg {si} sec{sec} {a['checkpoint']}->{b['checkpoint']}: {profile} {seg_dist:.0f}m ({mins:.0f}min)")
    sec_road[sec] = sec_road.get(sec,0)+seg_dist
    # cumulative along this segment
    cum=0.0; prev=None
    for lon,lat in seg_coords:
        if prev is not None: cum += hav_m(prev[1],prev[0],lat,lon)
        all_coords.append((lat,lon,sec,seg_dist,cum,mins,a,b))
        prev=(lon,lat)

print("section road totals vs official:")
for s in sorted(sec_road):
    print(f"  sec {s}: road {sec_road[s]:.0f}m official {OFFICIAL[s]}m scale {OFFICIAL[s]/sec_road[s]:.4f}")

# resample every 500m of CALIBRATED distance, per section
STEP=500.0
rows=[]
# group coords by section in order, track calibrated cumulative
sec_cum_road={}   # road metres elapsed within section
sec_cal_base={}   # calibrated distance at section start
cal_total=0.0
for s in sorted(OFFICIAL):
    sec_cal_base[s]=cal_total; cal_total+=OFFICIAL[s]
prev=None
# walk all_coords in order; maintain per-section road cum
cur_sec=None; road_in_sec=0.0; last_pt=None
# precompute per-point calibrated distance
pts_cal=[]
for (lat,lon,sec,seg_dist,cum_seg,mins,a,b) in all_coords:
    # cum_seg is within-segment; need within-section: accumulate
    pts_cal.append([lat,lon,sec,seg_dist,cum_seg,mins,a,b])
# compute within-section road position: iterate segments in order
sec_pos={}  # seg index -> road offset within section
# simpler: walk in order, detect section changes and segment starts
from collections import defaultdict
sec_road_pos=defaultdict(float)
ordered=[]
prev_coord=None
# rebuild: iterate all_coords; keep running road distance per section via consecutive haversine
run=defaultdict(float)
for (lat,lon,sec,seg_dist,cum_seg,mins,a,b) in all_coords:
    if prev_coord is not None and prev_coord[2]==sec:
        run[sec]+=hav_m(prev_coord[0],prev_coord[1],lat,lon)
    ordered.append((lat,lon,sec,run[sec],mins,a,b,seg_dist))
    prev_coord=(lat,lon,sec)
# resample
next_mark=0.0
total_cal=0.0
cur_sec=None
for (lat,lon,sec,road_pos,mins,a,b,seg_dist) in ordered:
    scale=OFFICIAL[sec]/sec_road[sec]
    cal_dist=sec_cal_base[sec]+road_pos*scale
    # leader time: fraction along its checkpoint segment = road_pos within section is not enough;
    # use cum_seg fraction: recompute from ordered position is complex; approximate with
    # time from segment start by road fraction within the segment:
    # (we stored seg_dist but not seg start; approximate via a["dt"] + frac*mins where frac from cum_seg)
    # cum_seg is stored in pts_cal order; here use road_pos proportion within segment is unavailable,
    # so fall back: time by global fraction within section is wrong. Instead use per-point segment frac:
    # NOTE: we recompute below from all_coords directly.
    pass
# --- redo time assignment properly: iterate all_coords with segment tracking ---
rows=[]
next_mark=0.0
prev_coord=None
run=defaultdict(float)
seg_start_road={}  # (sec, checkpoint_from) -> road pos at segment start
cur_key=None
for (lat,lon,sec,seg_dist,cum_seg,mins,a,b) in all_coords:
    key=(sec,a["checkpoint"],b["checkpoint"])
    if key!=cur_key:
        seg_start_road[key]=run[sec]
        cur_key=key
    if prev_coord is not None and prev_coord[2]==sec:
        run[sec]+=hav_m(prev_coord[0],prev_coord[1],lat,lon)
    prev_coord=(lat,lon,sec)
    scale=OFFICIAL[sec]/sec_road[sec]
    cal_dist=sec_cal_base[sec]+run[sec]*scale
    frac_seg=(run[sec]-seg_start_road[key])/seg_dist if seg_dist else 0
    frac_seg=max(0.0,min(1.0,frac_seg))
    t=a["dt"]+timedelta(minutes=frac_seg*mins)
    while next_mark <= cal_dist:
        rows.append({"point_id":len(rows)+1,"section":sec,
            "checkpoint_from":a["checkpoint"],"checkpoint_to":b["checkpoint"],
            "distance_from_start_m":int(next_mark),
            "leader_pass_time":t.strftime("%Y-%m-%d %H:%M"),
            "lat":round(lat,6),"lon":round(lon,6)})
        next_mark+=STEP
print("resampled points:",len(rows))
df=pd.DataFrame(rows)
elevs=[]
for s in range(0,len(df),100):
    chunk=df.iloc[s:s+100]
    param="|".join(f"{r.lat},{r.lon}" for r in chunk.itertuples())
    url="https://api.opentopodata.org/v1/srtm90m?locations="+urllib.parse.quote(param)
    with urllib.request.urlopen(url, timeout=60) as r:
        elevs += [x["elevation"] for x in json.load(r)["results"]]
df["elevation_m"]=elevs
df.to_csv("workspace/hakone-fabric-contest/data/course_pointcloud_500m_road.csv",index=False)
print(df.groupby("section")["elevation_m"].agg(["min","max","count"]).to_string())
print("elev overall:",df["elevation_m"].min(),df["elevation_m"].max())
print("total calibrated distance:", df["distance_from_start_m"].max()+500, "m (official 217100)")
