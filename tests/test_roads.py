import gzip
import json
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from vayupath.roads import compact_graph, read_grids, road_speed, save


@unittest.skipUnless(find_spec("networkx") and find_spec("shapely"), "Install requirements-routing.txt")
class GraphTests(unittest.TestCase):
    def setUp(self):
        import networkx as nx

        self.graph = nx.MultiDiGraph()
        self.graph.add_node(901, x=77, y=28)
        self.graph.add_node(105, x=77.01, y=28)
        self.bounds = (77, 28, 77.01, 28.01)

    def test_remap_ids_and_keep_parallel_one_way_roads(self):
        for length in (1000, 1200):
            self.graph.add_edge(105, 901, length=length, highway="primary")
        network = compact_graph(self.graph, "drive", self.bounds)
        self.assertEqual(network["nodes"], [[77, 28], [77.01, 28]])
        self.assertEqual(len(network["roads"]), 2)
        for road, length in zip(network["roads"], (1000, 1200)):
            self.assertEqual(road[:5], [1, 0, length, 35, "primary"])
            self.assertAlmostEqual(road[5][0], 77.005)
            self.assertEqual(road[5][1], 28)
            self.assertEqual(road[6], [])

    def test_curved_road_keeps_bend_and_uses_midpoint_along_line(self):
        from shapely.geometry import LineString

        bend = [77.005, 28.005]
        line = LineString([(77, 28), bend, (77.01, 28)])
        self.graph.add_edge(901, 105, length=1500, geometry=line)
        road = compact_graph(self.graph, "walk", self.bounds)["roads"][0]
        self.assertEqual(road[6], [bend])
        self.assertAlmostEqual(road[5][0], bend[0])
        self.assertAlmostEqual(road[5][1], bend[1])

    def test_skip_loops_and_nonpositive_lengths(self):
        self.graph.add_edge(901, 901, length=20)
        for length in (0, -10, 1000):
            self.graph.add_edge(901, 105, length=length)
        roads = compact_graph(self.graph, "walk", self.bounds)["roads"]
        self.assertEqual([road[:3] for road in roads], [[0, 1, 1000]])

    def test_reject_graph_without_roads(self):
        with self.assertRaisesRegex(ValueError, "No usable roads"):
            compact_graph(self.graph, "drive", self.bounds)


class RoadTests(unittest.TestCase):
    def test_gzip_round_trip_and_failed_update_preserve_snapshot(self):
        payload = {"nodes": [[77, 28]], "source": "© OpenStreetMap contributors"}
        with TemporaryDirectory() as directory, patch("vayupath.roads.OUTPUT", Path(directory)):
            save("walk.json.gz", payload)
            with self.assertRaises(ValueError):
                save("walk.json.gz", {"length": float("nan")})
            with gzip.open(Path(directory) / "walk.json.gz", "rt", encoding="utf-8") as file:
                self.assertEqual(json.load(file), payload)

    def test_walk_and_drive_assumptions(self):
        self.assertEqual(road_speed("footway", "walk"), 4.8)
        self.assertEqual(road_speed("primary_link", "drive"), 35)
        self.assertEqual(road_speed("unknown", "drive"), 20)

    def test_mixed_issue_times_are_rejected(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            grid = {
                "grid": {"width": 1, "height": 1},
                "cells": [None],
                "cell_fields": ["estimate", "lower", "upper", "nearest_km"],
                "unit": "µg/m³",
                "mode": "historical_replay",
                "method": "idw_grouped_v2",
                "issue_utc": "2026-11-21T17:30:00Z",
            }
            for horizon in (1, 3, 6, 24):
                grid["horizon_hours"] = horizon
                path = folder / f"grid_{horizon}h.json"
                path.write_text(json.dumps(grid))
            self.assertEqual(len(read_grids(folder)), 4)
            grid["issue_utc"] = "2026-11-21T18:30:00Z"
            path.write_text(json.dumps(grid))
            with self.assertRaisesRegex(ValueError, "issue_utc"):
                read_grids(folder)
