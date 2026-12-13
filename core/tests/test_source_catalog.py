import json
import tempfile
import unittest
from pathlib import Path

import source_catalog


class SourceCatalogTests(unittest.TestCase):
    def test_default_catalog_loads_and_has_country_packs(self):
        data = source_catalog.load_catalog()
        self.assertEqual({p["country_code"] for p in data["country_packs"]}, {"US", "IN"})

    def test_india_mbbs_map_has_all_four_phases(self):
        data = source_catalog.load_catalog()
        phases = data["india_mbbs_subject_map"]["phases"]
        self.assertEqual(len(phases), 4)
        self.assertIn("Anatomy", phases[0]["subjects"])
        self.assertIn("Pathology", phases[1]["subjects"])
        self.assertIn("General Medicine", phases[3]["subjects"])

    def test_dietetics_map_has_mnt_and_therapeutic_diets(self):
        data = source_catalog.load_catalog()
        subjects = data["india_dietetics_subject_map"]["subjects"]
        self.assertIn("Medical Nutrition Therapy", subjects)
        self.assertIn("Therapeutic Diets", subjects)

    def test_catalog_is_not_treated_as_ingestion_permission(self):
        data = source_catalog.load_catalog()
        candidates = source_catalog.ingestion_candidates(data)
        self.assertEqual([x["id"] for x in candidates], ["usda-fooddata-central-foundation-foods-2026-10"])

    def test_duplicate_resource_ids_are_rejected(self):
        data = source_catalog.load_catalog()
        data["country_packs"][1]["resources"].append(data["country_packs"][0]["resources"][0].copy())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            source_catalog.load_catalog_from_data(data)


if __name__ == "__main__":
    unittest.main()
