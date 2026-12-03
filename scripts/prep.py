"""Prepare open data for the Dubai digital-twin page.

Inputs (all OpenStreetMap-derived, ODbL; skyscraper list from Wikipedia, CC BY-SA):
  RAW  = layers.city cities/dubai/raw  (rail, roads, land, admin extracts of OSM)
  BLD  = sbgoud/dubai-3d public/data/buildings (OSM building footprints + heights)
Outputs in OUT: tiles.bin.gz (building vector tiles), base.json, stats.json
"""
import gzip, json, math, struct, sys
from pathlib import Path
import numpy as np
import shapely
from shapely.geometry import shape, Polygon, MultiPolygon, LineString, Point, box, mapping
from shapely.ops import unary_union
from scipy.spatial import cKDTree
import mapbox_vector_tile

RAW = Path(sys.argv[1]); BLD = Path(sys.argv[2]); OUT = Path(sys.argv[3]); OUT.mkdir(exist_ok=True)
SKY = Path(sys.argv[4])

LON0, LAT0 = 55.02, 24.96
M_LAT = 110574.0
M_LON = 111320.0 * math.cos(math.radians(LAT0))
# local metric projection for distances (centre of city)
CLAT = 25.15
KX = 111320.0 * math.cos(math.radians(CLAT)); KY = 110574.0
def loc(lon, lat): return ((np.asarray(lon) - 55.2) * KX, (np.asarray(lat) - CLAT) * KY)

# ---------------- buildings ----------------
idx = json.load(open(BLD / "index.json"))
blds = []  # (ring lonlat array, h, ft)
for c in idx["chunks"]:
    d = (BLD / c["file"]).read_bytes()
    assert d[:4] == b"DB3C"
    _, q = struct.unpack_from("<If", d, 4)
    o = 12
    nb, ox, oy = struct.unpack_from("<Iff", d, o); o += 12
    brs = np.frombuffer(d, "<u4", nb + 1, o); o += 4 * (nb + 1)
    nr = int(brs[-1])
    ridx = np.frombuffer(d, "<u4", nr, o); o += 4 * nr
    rvs = np.frombuffer(d, "<u4", nr + 1, o); o += 4 * (nr + 1)
    nv = int(rvs[-1])
    verts = np.frombuffer(d, "<i2", 2 * nv, o).reshape(-1, 2).astype(np.float64); o += 4 * nv
    hs = np.frombuffer(d, "<u2", nb, o); o += 2 * nb
    metas = np.frombuffer(d, "<u4", nb, o)
    xs = verts[:, 0] * q + ox; ys = verts[:, 1] * q + oy
    lon = LON0 + xs / M_LON; lat = LAT0 + ys / M_LAT
    for b in range(nb):
        rings = []
        for r in range(brs[b], brs[b + 1]):
            ri = ridx[r]; a, e = rvs[ri], rvs[ri + 1]
            rings.append(np.column_stack([lon[a:e], lat[a:e]]))
        blds.append((rings, hs[b] / 10.0, int(metas[b] & 0xF)))
print("buildings", len(blds))

polys = []
for rings, h, ft in blds:
    try:
        p = Polygon(rings[0], rings[1:]) if len(rings) > 1 else Polygon(rings[0])
        if not p.is_valid: p = p.buffer(0)
    except Exception:
        p = None
    polys.append(p)
keep = [i for i, p in enumerate(polys) if p is not None and not p.is_empty]
print("valid", len(keep))
cent = np.array([[polys[i].centroid.x, polys[i].centroid.y] for i in keep])
cx, cy = loc(cent[:, 0], cent[:, 1])
# footprint area m2
def area_m2(p):
    x, y = loc(*np.array(p.exterior.coords).T) if p.geom_type == "Polygon" else (None, None)
    if x is None: return sum(area_m2(g) for g in p.geoms)
    return abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2
areas = np.array([area_m2(polys[i]) for i in keep])
H = np.array([blds[i][1] for i in keep]); FT = np.array([blds[i][2] for i in keep])
floors = np.maximum(1, np.round(H / 3.3))
gfa = areas * floors

# ---------------- stations ----------------
rail = json.load(open(RAW / "rail.geojson"))
stations = []
def add(name, lon, lat, kind):
    x, y = loc(lon, lat)
    for s in stations:
        if s["kind"] == kind and math.hypot(s["_x"] - x, s["_y"] - y) < 250:
            return
    stations.append(dict(name=name, lon=round(lon, 5), lat=round(lat, 5), kind=kind, _x=float(x), _y=float(y)))
AR = {"إعمار العقارية": "Emaar Properties", "دبي فيستيفال سيتي": "Dubai Festival City", "سوق السيارات": "Ras Al Khor Industrial",
      "مدينة الأكاديمية": "Academic City", "مدينة العالمية 2": "International City 2", "واحة دبي السيليكون": "Dubai Silicon Oasis"}
for f in rail["features"]:
    g = f["geometry"]; p = f["properties"]
    if g["type"] != "Point": continue
    lon, lat = g["coordinates"]
    nm = p.get("name:en") or p.get("name")
    if p.get("railway") == "station" and p.get("station") == "subway":
        nm = AR.get(nm, nm)
        add(nm, lon, lat, "metro" if p.get("network") == "Dubai Metro" else "blue")
    elif p.get("railway") == "tram_stop" and p.get("network") in ("Dubai Tram", "ترام دبي"):
        add(nm, lon, lat, "tram")
# tram network tag may be missing on some stops: include tram stops that sit on tram lines
tram_lines = [shape(f["geometry"]) for f in rail["features"] if f["properties"].get("railway") == "tram"]
for f in rail["features"]:
    p = f["properties"]; g = f["geometry"]
    if g["type"] == "Point" and p.get("railway") == "tram_stop" and p.get("network") is None and p.get("operator") != "Emaar Properties":
        pt = Point(g["coordinates"])
        if any(l.distance(pt) < 0.0005 for l in tram_lines):
            add(p.get("name:en") or p.get("name"), *g["coordinates"], "tram")
from collections import Counter
print(Counter(s["kind"] for s in stations))
print(sorted(s["name"] for s in stations if s["kind"] == "tram"))

op = [s for s in stations if s["kind"] in ("metro", "tram")]
allst = stations
def nearest(sts):
    t = cKDTree(np.array([[s["_x"], s["_y"]] for s in sts]))
    d, j = t.query(np.column_stack([cx, cy]))
    return d, j
d_op, j_op = nearest(op)
d_all, _ = nearest(allst)
tree_b = cKDTree(np.column_stack([cx, cy]))
for s in stations:
    ii = tree_b.query_ball_point([s["_x"], s["_y"]], 800)
    s["b800"] = len(ii); s["gfa800"] = int(gfa[ii].sum())
    ii4 = tree_b.query_ball_point([s["_x"], s["_y"]], 400)
    s["b400"] = len(ii4)

# ---------------- coast ----------------
land = json.load(open(RAW / "land.geojson"))
lg = unary_union([shape(f["geometry"]) for f in land["features"]])
frame = box(54.85, 24.70, 55.80, 25.55)
bnd = lg.boundary
inner = frame.buffer(-0.0005)
coast = bnd.intersection(inner)  # drop frame edges
# sample coastline densely in local metres
pts = []
for ln in getattr(coast, "geoms", [coast]):
    if ln.length == 0: continue
    n = max(2, int(ln.length / 0.0003))
    for k in range(n + 1):
        p = ln.interpolate(k / n, normalized=True); pts.append((p.x, p.y))
pts = np.array(pts); px, py = loc(pts[:, 0], pts[:, 1])
d_coast, _ = cKDTree(np.column_stack([px, py])).query(np.column_stack([cx, cy]))
print("coast pts", len(pts))

# ---------------- stats ----------------
N = len(keep); G = gfa.sum()
def share(mask): return dict(b=int(mask.sum()), bp=round(100 * mask.sum() / N, 1), g=int(gfa[mask].sum()), gp=round(100 * gfa[mask].sum() / G, 1))
stats = dict(
    buildings=N, gfa=int(G),
    tall={k: int(v) for k, v in [("over100", (H >= 100).sum()), ("over200", (H >= 200).sum()), ("over300", (H >= 300).sum())]},
    walk={str(r): share(d_op <= r) for r in (400, 800, 1200)},
    walk_blue={str(r): share(d_all <= r) for r in (400, 800, 1200)},
    coast={str(r): share(d_coast <= r) for r in (250, 500, 1000)},
    stations=Counter(s["kind"] for s in stations),
)
# top stations by floor area within 800 m
stats["top"] = [dict(name=s["name"], kind=s["kind"], b=s["b800"], g=s["gfa800"]) for s in sorted(op, key=lambda s: -s["gfa800"])[:8]]
stats["blue_top"] = [dict(name=s["name"], b=s["b800"], g=s["gfa800"]) for s in sorted([s for s in stations if s["kind"] == "blue"], key=lambda s: -s["gfa800"])]
json.dump(stats, open(OUT / "stats.json", "w"), indent=1)
print(json.dumps(stats, indent=1)[:2500])

# ---------------- base layers (geojson) ----------------
def r5(geom, tol):
    g = shapely.set_precision(geom.simplify(tol, preserve_topology=True), 1e-5)
    return mapping(g)
feats = {}
# land clipped to view region
view = box(54.95, 24.88, 55.55, 25.42)
feats["land"] = [dict(type="Feature", properties={}, geometry=r5(lg.intersection(view), 0.00004))]
roads = json.load(open(RAW / "roads.geojson"))
CL = {"motorway": 1, "trunk": 1, "motorway_link": 2, "trunk_link": 2, "primary": 3, "secondary": 4, "tertiary": 5}
rf = []
for f in roads["features"]:
    g = shape(f["geometry"])
    if not g.intersects(view): continue
    p = f["properties"]
    rf.append(dict(type="Feature", properties=dict(c=CL[p["highway"]]), geometry=r5(g, 0.00003)))
feats["roads"] = rf
rl = []
for f in rail["features"]:
    p = f["properties"]; g = f["geometry"]
    if g["type"] != "LineString": continue
    k = p.get("railway")
    if k == "construction" and p.get("construction") in ("subway", "rail", "light_rail", None):
        k = "construction"
    elif k not in ("subway", "tram"): continue
    if p.get("name") in ("Dubai Trolley", "A testing track."): continue
    col = (p.get("colour") or "").lower()
    rl.append(dict(type="Feature", properties=dict(k=k, n=p.get("name") or "", col=col), geometry=r5(shape(g), 0.00001)))
feats["rail"] = rl
feats["stations"] = [dict(type="Feature", properties={k: v for k, v in s.items() if not k.startswith("_") and k not in ("lon", "lat")},
                          geometry=dict(type="Point", coordinates=[s["lon"], s["lat"]])) for s in stations]
# communities: OSM admin 8-10 inside Dubai emirate
adm = json.load(open(RAW / "admin.geojson"))
dub = [shape(f["geometry"]) for f in adm["features"] if f["properties"].get("admin_level") == "4" and (f["properties"].get("name:en") or "").startswith("Dubai")]
dub = unary_union(dub) if dub else None
com = []
for f in adm["features"]:
    p = f["properties"]
    if p.get("admin_level") not in ("8", "9", "10"): continue
    g = shape(f["geometry"])
    if dub is not None and not dub.contains(g.representative_point()): continue
    rp = g.representative_point()
    if not view.contains(rp): continue
    com.append(dict(name=p.get("name:en") or p.get("name"), lon=round(rp.x, 5), lat=round(rp.y, 5), a=round(g.area * KX * KY / 1e6, 2)))
com.sort(key=lambda c: -c["a"])
feats["communities"] = com
sky = json.load(open(SKY))
feats["towers"] = [dict(name=f["properties"]["name"], h=f["properties"]["h"], fl=f["properties"].get("floors"), y=f["properties"].get("year"),
                        uc=f["properties"].get("uc"), lon=f["geometry"]["coordinates"][0], lat=f["geometry"]["coordinates"][1]) for f in sky["features"]]
json.dump(feats, open(OUT / "base.json", "w"), separators=(",", ":"))
print("communities", len(com), "roads", len(rf), "rail", len(rl), "towers", len(feats["towers"]))

# ---------------- building vector tiles ----------------
R = 6378137.0
def merc(lon, lat):
    return np.radians(lon) * R, np.log(np.tan(np.pi / 4 + np.radians(lat) / 2)) * R
mpolys = []
for n, i in enumerate(keep):
    p = polys[i]
    mpolys.append(shapely.transform(p, lambda a: np.column_stack(merc(a[:, 0], a[:, 1]))))
mpolys = np.array(mpolys, dtype=object)
tree = shapely.STRtree(mpolys)
props = [dict(h=round(float(H[k]), 1), t=int(FT[k]), s=int(round(d_op[k] / 10) * 10), sb=int(round(d_all[k] / 10) * 10), c=int(round(d_coast[k] / 10) * 10)) for k in range(N)]
W = 2 * math.pi * R
def tile_bounds(z, x, y):
    s = W / 2 ** z
    return (-W / 2 + x * s, W / 2 - (y + 1) * s, -W / 2 + (x + 1) * s, W / 2 - y * s)
def lon2x(lon, z): return int((lon + 180) / 360 * 2 ** z)
def lat2y(lat, z):
    r = math.radians(lat); return int((1 - math.log(math.tan(r) + 1 / math.cos(r)) / math.pi) / 2 * 2 ** z)
minlon, minlat, maxlon, maxlat = cent[:, 0].min(), cent[:, 1].min(), cent[:, 0].max(), cent[:, 1].max()
tiles = {}
for z in (10, 11, 12, 13, 14):
    # thinning by zoom: drop small low buildings at low zoom
    amin = {10: 20000, 11: 6000, 12: 1500, 13: 250, 14: 0}[z]; hmin = {10: 90, 11: 50, 12: 40, 13: 20, 14: 0}[z]
    ok = (areas >= amin) | (H >= hmin)
    for x in range(lon2x(minlon, z), lon2x(maxlon, z) + 1):
        for y in range(lat2y(maxlat, z), lat2y(minlat, z) + 1):
            b = tile_bounds(z, x, y)
            buf = (b[2] - b[0]) * 8 / 4096
            clip = box(b[0] - buf, b[1] - buf, b[2] + buf, b[3] + buf)
            ids = tree.query(clip)
            ids = [k for k in ids if ok[k]]
            if not ids: continue
            fs = []
            for k in ids:
                g = mpolys[k]
                # assign each building to the tile holding its centroid, unclipped,
                # so extrusions never get cut walls at tile edges
                c = g.centroid
                if not (b[0] <= c.x < b[2] and b[1] <= c.y < b[3]): continue
                fs.append(dict(geometry=g, properties=props[k]))
            if not fs: continue
            data = mapbox_vector_tile.encode([dict(name="b", features=fs)], default_options=dict(quantize_bounds=b, extents=4096, y_coord_down=False))
            tiles[(z, x, y)] = data
    print("z", z, sum(1 for k in tiles if k[0] == z), sum(len(v) for k, v in tiles.items() if k[0] == z) / 1e6, "MB")
# pack: header json length + json index + blobs
index = []; blob = bytearray()
for (z, x, y), d in sorted(tiles.items()):
    index.append([z, x, y, len(blob), len(d)]); blob += d
hj = json.dumps(index, separators=(",", ":")).encode()
packed = struct.pack("<I", len(hj)) + hj + bytes(blob)
(OUT / "tiles.bin.gz").write_bytes(gzip.compress(packed, 9))
print("tiles packed", len(packed) / 1e6, "MB gz", (OUT / "tiles.bin.gz").stat().st_size / 1e6)
