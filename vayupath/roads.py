"""Prepare the offline road networks and a matching forecast snapshot."""

import argparse
import gzip
import json
from pathlib import Path

CENTRAL_DELHI = (77.16, 28.57, 77.27, 28.67)
OUTPUT = Path(__file__).resolve().parents[1] / "routing" / "data"
DRIVE_KMH = {"motorway": 60, "trunk": 45, "primary": 35, "secondary": 30,
             "tertiary": 25, "residential": 15, "service": 10}


def read_grids(folder):
    grids = []
    for hours in (1, 3, 6, 24):
        grid = json.loads((folder / f"grid_{hours}h.json").read_text(encoding="utf-8"))
        if grid["horizon_hours"] != hours or grid["unit"] != "µg/m³":
            raise ValueError("Unexpected forecast horizon or unit")
        if grid["cell_fields"] != ["estimate", "lower", "upper", "nearest_km"]:
            raise ValueError("Unexpected grid cell format")
        layout = grid["grid"]
        if len(grid["cells"]) != layout["width"] * layout["height"]:
            raise ValueError("Incomplete grid")
        for key in ("grid", "issue_utc", "method", "mode"):
            if grids and grid[key] != grids[0][key]:
                raise ValueError(f"Forecasts disagree on {key}")
        grids.append(grid)
    return grids


def road_speed(highway, mode):
    if mode == "walk":
        return 4.8
    return DRIVE_KMH.get(highway.removesuffix("_link"), 20)


def compact_graph(graph, mode, bbox):
    ids = {node: index for index, node in enumerate(graph.nodes)}
    nodes = [[round(data["x"], 6), round(data["y"], 6)]
             for _, data in graph.nodes(data=True)]
    roads = []
    for start, end, data in graph.edges(data=True):
        length = float(data["length"])
        if start == end or length <= 0:
            continue
        highway = data.get("highway", "road")
        if isinstance(highway, list):
            highway = sorted(highway)[0]
        speed = road_speed(highway, mode)
        a, b = ids[start], ids[end]
        line = data.get("geometry")
        if line is None:
            middle = [(x + y) / 2 for x, y in zip(nodes[a], nodes[b])]
            bends = []
        else:
            point = line.interpolate(0.5, normalized=True)
            middle = [point.x, point.y]
            bends = [[round(x, 6), round(y, 6)] for x, y in list(line.coords)[1:-1]]
        roads.append([a, b, length, speed, highway, middle, bends])
    if not roads:
        raise ValueError(f"No usable roads for {mode}")
    return {"mode": mode, "bbox": bbox, "nodes": nodes, "roads": roads,
            "source": "© OpenStreetMap contributors · ODbL"}


def save(name, payload):
    path = OUTPUT / name
    temp = path.with_suffix(".part")
    with gzip.open(temp, "wt", encoding="utf-8") as file:
        json.dump(payload, file, separators=(",", ":"), allow_nan=False)
    temp.replace(path)
    print(path.name, path.stat().st_size, "bytes")


def build(folder, bbox, grids_only=False):
    grids = read_grids(folder)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if not grids_only:
        import osmnx as ox

        for mode in ("walk", "drive"):
            graph = ox.graph_from_bbox(bbox, network_type=mode, simplify=True)
            save(f"{mode}.json.gz", compact_graph(graph, mode, bbox))
    save("forecasts.json.gz", grids)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("grid_folder", type=Path)
    parser.add_argument("--bbox", nargs=4, type=float, default=CENTRAL_DELHI,
                        metavar=("WEST", "SOUTH", "EAST", "NORTH"))
    parser.add_argument("--grids-only", action="store_true")
    args = parser.parse_args()
    build(args.grid_folder, tuple(args.bbox), args.grids_only)
