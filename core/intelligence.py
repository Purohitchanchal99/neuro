"""Neuronox's first consent-aware specialist orchestration layer.

This module routes a message to a bounded specialist mode and prepares only
currently-consented, user-approved memory for that mode. It does not diagnose,
prescribe, or treat user-reported memories as verified clinical facts.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import memory


@dataclass(frozen=True)
class Specialist:
    key: str
    label: str
    description: str
    rules: tuple[str, ...]


SPECIALISTS: dict[str, Specialist] = {
    "medical_guide": Specialist(
        "medical_guide", "Medical Guide", "General health education and care navigation",
        ("Do not diagnose or claim certainty.",
         "Use only retrieved, approved knowledge for health claims.",
         "For red flags, direct the person to urgent in-person care.")),
    "dietitian": Specialist(
        "dietitian", "AI Dietitian", "Food, nutrition and healthy-eating education",
        ("For this initial MVP, limit personalised plans to generally healthy adults.",
         "Do not prescribe therapeutic diets for diabetes, kidney disease, pregnancy or other complex conditions.",
         "Ask about budget, food availability and preferences when needed; do not invent nutrient values.")),
    "mental_wellness": Specialist(
        "mental_wellness", "Mental Wellness", "Supportive wellbeing education",
        ("Be empathetic and non-judgmental; do not diagnose a mental disorder.",
         "Offer low-risk evidence-based coping education only when supported by retrieved sources.",
         "If immediate self-harm risk is present, emergency/crisis safety flow takes priority.")),
    "care_navigation": Specialist(
        "care_navigation", "Care Navigation", "Preparing for and navigating professional care",
        ("Help organise questions, symptoms and records for a qualified clinician.",
         "Do not replace triage by emergency services or a clinician.",
         "Do not imply that a provider, appointment or service has been contacted.")),
}

# Conservative keyword routing only selects a response style. It is not a diagnosis.
_KEYWORDS = {
    "dietitian": (
        "diet", "nutrition", "food", "meal", "calorie", "protein", "weight loss",
        "weight gain", "breakfast", "lunch", "dinner", "khana", "diet plan", "nashta",
        "khुराक", "खाना", "वजन", "पोषण", "आहार", "रोटी", "dal", "dal-chawal",
    ),
    "mental_wellness": (
        "stress", "anxiety", "anxious", "panic", "sad", "lonely", "mood", "sleep",
        "overwhelmed", "depressed", "tension", "ghabrahat", "udaas", "pareshan",
        "neend", "तनाव", "घबराहट", "उदास", "नींद",
    ),
    "care_navigation": (
        "doctor appointment", "which doctor", "specialist", "hospital", "prepare for doctor",
        "doctor ko kya", "report lekar", "second opinion", "clinic", "किस डॉक्टर", "अस्पताल",
    ),
}


def select_specialist(message: str) -> Specialist:
    text = " ".join((message or "").casefold().split())
    # Only route when one specialist has a clear positive match. Ties fall back safely.
    matches = [key for key, words in _KEYWORDS.items() if any(w in text for w in words)]
    if len(matches) == 1:
        return SPECIALISTS[matches[0]]
    return SPECIALISTS["medical_guide"]


def _memory_allowed_for_specialist(category: str, specialist_key: str) -> bool:
    if specialist_key == "dietitian":
        return category in {"diet_preference", "allergy", "health_preference", "condition"}
    if specialist_key == "mental_wellness":
        return category in {"conversation_detail", "health_preference"}
    if specialist_key == "care_navigation":
        return category in {"condition", "allergy", "medication", "health_preference"}
    return category in {"condition", "allergy", "medication", "health_preference"}


def patient_context(conn: Any, user_id: str, specialist_key: str) -> tuple[str, int]:
    """Return a prompt-safe summary of current, approved memories only.

    memory.usable_memories enforces consent and freshness; stale items and
    pending proposals are deliberately excluded. Values remain user-reported.
    """
    state = memory.usable_memories(conn, user_id)
    current = [item for item in state["current"]
               if _memory_allowed_for_specialist(item["category"], specialist_key)]
    if not current:
        return "", 0
    lines = [
        "Patient context (user-reported, explicitly consented and approved; NOT clinically verified):"
    ]
    for item in current[:12]:
        category = item["category"].replace("_", " ")
        value = str(item["value"]).replace("\n", " ")[:200]
        lines.append(f"- {category}: {value} [user-reported; reconfirmation status: current]")
    lines.append("Treat this context as user-reported information, not a diagnosis. Ask the user to confirm anything that may have changed.")
    return "\n".join(lines), len(current[:12])


def specialist_instructions(specialist: Specialist) -> str:
    rules = "\n".join(f"- {rule}" for rule in specialist.rules)
    return (f"Active specialist mode: {specialist.label}. {specialist.description}.\n"
            f"Specialist constraints:\n{rules}\n"
            "The selected mode is a response focus, not proof of a condition or a clinical assessment.")
