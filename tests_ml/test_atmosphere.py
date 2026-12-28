import unittest

import numpy as np
import pandas as pd

from vayupath.ml.atmosphere import HOUR, mixing, transport, wind_changes


class AtmosphereTests(unittest.TestCase):
    def test_inversion_and_lag(self):
        issue = pd.Timestamp("2026-11-10T09:30Z")
        rows = pd.DataFrame(dict(issue=[issue], city=["Delhi"]))
        archive = pd.DataFrame(dict(city="Delhi", time=[issue.floor("h") - 6 * HOUR, issue.floor("h")],
                                    temperature_2m=[15, 20], temperature_100m=[18, 19],
                                    boundary_layer_height=[80, 450])).set_index(["city", "time"])
        result = mixing(rows, archive)
        self.assertEqual(result.inversion_proxy.iloc[0], 3)
        self.assertEqual(result.mixing_height.iloc[0], 80)

    def test_turn_wraps_and_ignores_calm_wind(self):
        def wind(degrees):
            angle = np.radians(degrees)
            return pd.DataFrame(dict(wind_east=[np.sin(angle), 0], wind_north=[np.cos(angle), 0],
                                     wind_speed_10m=[1, 0]))
        changes = wind_changes(wind(359), wind(1))
        self.assertAlmostEqual(changes.wind_turn_degrees.iloc[0], 2)
        self.assertTrue(pd.isna(changes.wind_turn_degrees.iloc[1]))

    def test_only_upwind_and_released(self):
        hours = pd.date_range("2026-11-01", periods=2, freq="h", tz="UTC")
        history = pd.DataFrame([[150, 50, 400], [900, 600, 800]], index=hours)
        sites = pd.DataFrame(dict(latitude=28.6, longitude=[77, 77.01, 77.02]))
        rows = pd.DataFrame(dict(location_id=[1], issue=[hours[1]]))
        east = pd.DataFrame(dict(wind_east=[1.], wind_north=[0.], wind_speed_10m=[1.]))
        result = transport(rows, east, east, history, sites)
        self.assertAlmostEqual(result.upwind_pm.iloc[0], 150)
