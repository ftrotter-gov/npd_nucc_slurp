"""Offline checks for the CMS refresh and the published crosswalk."""
import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import requests

import Step60_download_cms_crosswalk as cms


def cms_row(specialty, taxonomy, label="General Practice"):
    return {
        cms.SPECIALTY: specialty, cms.PROVIDER: label,
        cms.TAXONOMY: taxonomy, cms.DESCRIPTION: "Taxonomy description",
    }


def response(payload):
    result = Mock()
    result.json.return_value = payload
    return result


class CrosswalkTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.nucc = self.data / "merged_nucc_data.csv"
        self.nucc.write_text(
            "combined_code,scraped_code_id,scraped_deactivation_date\n"
            ",100,\n208D00000X,1997,\n282N00000X,2479,2023-01-01\n",
            encoding="utf-8",
        )

    @patch.object(cms, "PAGE_SIZE", 2)
    def test_refresh_pages_and_preserves_many_to_many_mappings(self):
        raw = [
            cms_row("01", " 208D00000X "),
            cms_row("A0[7]", "282N00000X", "Hospital-General"),
            cms_row("A0[7]", "282N00000X", "Hospital-Acute Care"),
            cms_row("02", "208D00000X"),
            cms_row("02", "999999999X"),
            cms_row("73", None),
            cms_row("C9", " "),
        ]
        session = Mock()
        session.get.side_effect = [response({"total_rows": len(raw)})] + [
            response(raw[i:i + 2]) for i in range(0, len(raw), 2)
        ]
        report = cms.refresh(session, self.data)
        stats, *pages = session.get.call_args_list
        self.assertEqual(stats.args[0], cms.CMS_URL + "/stats")
        self.assertTrue(all(call.args[0] == cms.CMS_URL for call in pages))
        self.assertEqual([call.kwargs["params"] for call in pages],
                         [{"size": 2, "offset": i} for i in (0, 2, 4, 6)])

        self.assertEqual(json.loads((self.data / f"{cms.STEM}.json").read_text()), raw)
        with (self.data / f"{cms.STEM}.csv").open(newline="") as source:
            rows = list(csv.DictReader(source))
        self.assertEqual([row["medicare_specialty_code"] for row in rows],
                         ["01", "A0", "A0", "02", "02", "73", "C9"])
        self.assertEqual(rows[0]["nucc_taxonomy_code"], "208D00000X")
        self.assertEqual(rows[0]["nucc_code_id"], "1997")
        self.assertEqual(rows[1]["medicare_specialty_code_raw"], "A0[7]")
        self.assertEqual(rows[1]["nucc_deactivation_date"], "2023-01-01")
        self.assertEqual([row["medicare_provider_supplier_type_description"] for row in rows[1:3]],
                         ["Hospital-General", "Hospital-Acute Care"])
        self.assertEqual([row["nucc_match"] for row in rows],
                         ["matched"] * 4 + ["unmatched", "no_taxonomy", "no_taxonomy"])
        self.assertIn("Taxonomy codes with multiple Medicare specialties: 1", report)
        self.assertIn("Taxonomy codes absent from the NUCC merge: 1 — 999999999X", report)
        self.assertIn("Taxonomy codes with a NUCC deactivation date: 1 — 282N00000X", report)
        self.assertEqual((self.data / f"{cms.STEM}_summary.txt").read_text(), report)

    def test_failed_download_keeps_all_existing_outputs(self):
        files = [self.data / (cms.STEM + suffix) for suffix in (".csv", ".json", "_summary.txt")]
        for path in files:
            path.write_text("previous version")
        good = cms_row("01", "208D00000X")
        error = response(None)
        error.raise_for_status.side_effect = requests.HTTPError("CMS unavailable")
        for failure, replies in [
            ("HTTP", [response({"total_rows": 1}), error]),
            ("empty release", [response({"total_rows": 0})]),
            ("short download", [response({"total_rows": 2}), response([good]), response([])]),
            ("count changed", [response({"total_rows": 1}), response([good, good])]),
            ("changed fields", [response({"total_rows": 1}), response([{"code": "01"}])]),
            ("numeric specialty", [response({"total_rows": 1}), response([cms_row(1, None)])]),
        ]:
            with self.subTest(failure=failure):
                session = Mock()
                session.get.side_effect = replies
                with self.assertRaises((ValueError, requests.HTTPError)):
                    cms.refresh(session, self.data)
                for path in files:
                    self.assertEqual(path.read_text(), "previous version")

    def test_ambiguous_nucc_join_is_rejected(self):
        with self.nucc.open("a") as target:
            target.write("208D00000X,1998,\n")
        with self.assertRaisesRegex(ValueError, "Duplicate NUCC code"):
            cms.read_nucc(self.nucc)

    def test_repository_outputs_match_cms_and_nucc_inputs(self):
        data = Path(cms.__file__).parent / "data"
        raw = json.loads((data / f"{cms.STEM}.json").read_text(encoding="utf-8"))
        self.assertTrue(raw)
        expected = list(cms.normalize(raw, cms.read_nucc(data / "merged_nucc_data.csv")))
        with (data / f"{cms.STEM}.csv").open(newline="", encoding="utf-8") as source:
            self.assertEqual(list(csv.DictReader(source)), expected)
        report = (data / f"{cms.STEM}_summary.txt").read_text(encoding="utf-8")
        self.assertEqual(report, cms.summary(expected))
