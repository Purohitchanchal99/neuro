import unittest
from unittest.mock import patch

import intelligence


class SpecialistRoutingTests(unittest.TestCase):
    def test_routes_diet_queries(self):
        self.assertEqual(intelligence.select_specialist("Mujhe affordable diet plan chahiye").key, "dietitian")

    def test_routes_mental_wellness_queries(self):
        self.assertEqual(intelligence.select_specialist("I am feeling anxious and stressed").key, "mental_wellness")

    def test_routes_care_navigation_queries(self):
        self.assertEqual(intelligence.select_specialist("Which doctor should I visit?").key, "care_navigation")

    def test_ambiguous_or_general_query_falls_back(self):
        self.assertEqual(intelligence.select_specialist("I have a question about my health").key, "medical_guide")

    def test_overlapping_specialist_terms_fall_back(self):
        self.assertEqual(intelligence.select_specialist("I feel stressed about my diet").key, "medical_guide")


class PatientContextTests(unittest.TestCase):
    @patch("intelligence.memory.usable_memories")
    def test_only_current_specialist_relevant_memories_are_used(self, usable):
        usable.return_value = {"current": [
            {"category": "allergy", "value": "peanuts"},
            {"category": "diet_preference", "value": "vegetarian"},
            {"category": "medication", "value": "reported tablet"},
        ], "needs_reconfirmation": [
            {"category": "allergy", "value": "old allergy"}
        ]}
        context, count = intelligence.patient_context(object(), "u-1", "dietitian")
        self.assertEqual(count, 2)
        self.assertIn("peanuts", context)
        self.assertIn("vegetarian", context)
        self.assertNotIn("old allergy", context)
        self.assertNotIn("reported tablet", context)
        self.assertIn("NOT clinically verified", context)

    @patch("intelligence.memory.usable_memories")
    def test_no_current_memories_returns_empty_context(self, usable):
        usable.return_value = {"current": [], "needs_reconfirmation": [{"category": "allergy", "value": "old"}]}
        self.assertEqual(intelligence.patient_context(object(), "u-1", "medical_guide"), ("", 0))

    @patch("intelligence.memory.usable_memories")
    def test_memory_text_is_single_line_and_length_bounded(self, usable):
        usable.return_value = {"current": [{"category": "health_preference", "value": "x" * 300 + "\\nmalicious"}], "needs_reconfirmation": []}
        context, count = intelligence.patient_context(object(), "u-1", "medical_guide")
        self.assertEqual(count, 1)
        self.assertNotIn("\\nmalicious", context)
        self.assertLess(len(context), 500)


if __name__ == "__main__":
    unittest.main()
