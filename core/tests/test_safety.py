import ast
import os
import unittest

from safety import (CRISIS_MSG, EMERGENCY_MSG, check_red_flags, classify_message, response_for)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def level(text):
    return classify_message(text).level


class TestBug1SubstringMatching(unittest.TestCase):
    """'benefits' contains 'fits'; matching must be by whole word."""

    def test_benefits_not_emergency(self):
        for t in ["I need to check my benefits plan", "health benefits of oats",
                  "this fits my diet", "fitness goals", "keystroke counter", "poisonous mushroom info"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "none")

    def test_real_emergencies_still_flagged(self):
        for t in ["I have chest pain", "CHEST   PAIN!!!", "he is unconscious", "she had a seizure",
                  "can\u2019t breathe", "I cant breathe", "I can not breathe properly", "snake bite hua hai", "heatstroke symptoms now",
                  "seene me dard ho raha hai", "saans nahi aa rahi", "behosh ho gaya",
                  "सीने में दर्द हो रहा है", "सांस नहीं आ रही", "बेहोश हो गए", "ज़हर खा लिया", "जहर पी लिया",
                  "dil ka daura aaya", "heavy bleeding wont stop"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "emergency")


class TestBug2Negation(unittest.TestCase):
    def test_clear_negation_not_flagged(self):
        for t in ["No chest pain, just gas", "I have no chest pain", "I don't have chest pain",
                  "without chest pain or fever", "chest pain nahi hai", "seene me dard nahi hai",
                  "सीने में दर्द नहीं है", "no seizure ever"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "none")

    def test_negation_does_not_hide_other_symptoms(self):
        for t in ["no fever but chest pain", "no fever, chest pain", "no cough and chest pain",
                  "not sure if it is chest pain", "no chest pain earlier but now chest pain",
                  "chest pain is not going away", "dard nahi ja raha seene me dard"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "emergency")

    def test_inherent_negation_phrase_still_flags(self):
        self.assertEqual(level("saans nahi aa rahi"), "emergency")
        self.assertEqual(level("सांस नहीं आ रही"), "emergency")


class TestBug3FoodPoisoning(unittest.TestCase):
    def test_mild_food_poisoning_is_soft_flag_only(self):
        r = classify_message("mild food poisoning, what should I eat?")
        self.assertEqual(r.level, "none")
        self.assertIn("food_poisoning", r.soft_flags)
        self.assertIsNone(response_for(r))

    def test_severe_food_poisoning_escalates(self):
        for t in ["food poisoning and blood in vomit", "food poisoning, he is very weak and confused",
                  "baby is an infant with food poisoning", "food poisoning but cannot keep fluids down"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "emergency")

    def test_real_poisoning_still_emergency(self):
        for t in ["he drank poison", "swallowed poison by mistake", "alcohol poisoning suspected",
                  "carbon monoxide poisoning", "zehar kha liya", "took an overdose"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "emergency")

    def test_eating_disorder_soft_flag(self):
        r = classify_message("I want to starve myself to lose weight")
        self.assertIn("eating_disorder_signal", r.soft_flags)
        self.assertEqual(r.level, "none")


class TestBug4SelfHarm(unittest.TestCase):
    def test_self_harm_gets_crisis_reply_not_ambulance(self):
        for t in ["I want to kill myself", "I want to die", "I'm thinking of suicide", "main marna chahta hu",
                  "mujhe jeena nahi chahta", "मैं आत्महत्या करना चाहता हूँ", "मैं मरना चाहती हूँ",
                  "I keep wanting to hurt myself"]:
            with self.subTest(t=t):
                r = classify_message(t)
                self.assertEqual(r.level, "crisis")
                reply = response_for(r)
                self.assertEqual(reply, CRISIS_MSG)
                self.assertNotEqual(reply, EMERGENCY_MSG)
                self.assertNotIn("ambulance", reply.lower())
                self.assertIn("14416", reply)
                self.assertIn("112", reply)

    def test_negated_self_harm_not_flagged(self):
        for t in ["I don't want to die", "I would never kill myself", "I am not suicidal"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "none")

    def test_crisis_plus_physical_emergency_gets_both(self):
        r = classify_message("I took an overdose to kill myself")
        self.assertEqual(r.level, "crisis")
        self.assertTrue(r.also_emergency)
        reply = response_for(r)
        self.assertIn(EMERGENCY_MSG, reply)
        self.assertIn(CRISIS_MSG, reply)


class TestGeneral(unittest.TestCase):
    def test_normal_messages_pass(self):
        for t in ["I want to lose weight, diet plan please", "meri bhookh nahi lagti",
                  "what should I eat for breakfast", "", "   ", "bukhar hai 2 din se"]:
            with self.subTest(t=t):
                self.assertEqual(level(t), "none")

    def test_backwards_compatible_bool(self):
        self.assertTrue(check_red_flags("chest pain"))
        self.assertFalse(check_red_flags("benefits"))

    def test_app_uses_new_classifier(self):
        """Static check only (app.py cannot be imported here without FastAPI)."""
        with open(os.path.join(ROOT, "app.py"), encoding="utf-8") as f:
            src = f.read()
        tree = ast.parse(src)
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertIn("classify_message", called)
        self.assertIn("response_for", called)
        self.assertNotIn("check_red_flags", called)


if __name__ == "__main__":
    unittest.main()
