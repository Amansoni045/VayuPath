"""Export named roads from the cached OSMnx downloads for local location search."""

import json
from collections import defaultdict
from pathlib import Path

from .roads import CENTRAL_DELHI


def road_lines(path):
    elements = json.loads(path.read_text())["elements"]
    nodes = {e["id"]: (e["lon"], e["lat"]) for e in elements if e["type"] == "node"}
    west, south, east, north = CENTRAL_DELHI
    for way in elements:
        tags = way.get("tags", {})
        if way["type"] != "way" or not tags.get("highway") or not tags.get("name"):
            continue
        line = []
        for node in way["nodes"]:
            lon, lat = nodes[node]
            if west <= lon <= east and south <= lat <= north:
                line.append([round(lon, 6), round(lat, 6)])
            else:
                if len(line) > 1:
                    yield tags["name"], line
                line = []
        if len(line) > 1:
            yield tags["name"], line


if __name__ == "__main__":
    roads = defaultdict(list)
    for path in sorted(Path("cache").glob("*.json")):
        for name, line in road_lines(path):
            if line not in roads[name]:
                roads[name].append(line)
    if not roads:
        raise SystemExit("Prepare the Central Delhi road graphs first")
    output = Path("frontend/lib/streets.json")
    with output.open("w") as file:
        file.write("{\n")
        for i, name in enumerate(sorted(roads)):
            if i:
                file.write(",\n")
            file.write(json.dumps(name) + ":" + json.dumps(roads[name], separators=(",", ":")))
        file.write("\n}\n")
    print(len(roads), "named roads")
