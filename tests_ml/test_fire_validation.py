import unittest

import pandas as pd

from vayupath.ml.fire_validation import fire_counts


class FireTests(unittest.TestCase):
    def setUp(self):
        self.issue = pd.Series(pd.to_datetime(["2025-11-03 06:00"], utc=True), index=[9])
        self.fires = pd.DataFrame(dict(acq_date=["2025-11-01"] * 2 + ["2025-11-02"] * 2,
                                       acq_time=[559, 600, 559, 600], latitude=30, longitude=75,
                                       satellite="N", confidence="n", type=0))

    def test_only_previous_day_with_release_lag(self):
        self.assertEqual(fire_counts(self.issue, self.fires).loc[9], 2)
        self.fires.loc[3, "acq_time"] = 2359
        self.assertEqual(fire_counts(self.issue, self.fires).loc[9], 2)

    def test_missing_archive_is_unknown(self):
        self.assertTrue(fire_counts(self.issue, self.fires.iloc[:2]).isna().all())

    def test_excludes_low_confidence_nonvegetation_and_distant_detections(self):
        for column, value in [("confidence", "l"), ("type", 2), ("latitude", 23), ("longitude", 80)]:
            self.assertEqual(fire_counts(self.issue, self.fires.assign(**{column: value})).loc[9], 0)
