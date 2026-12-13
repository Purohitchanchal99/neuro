"""Controlled vocabularies. Single source of truth for schemas, validation and docs."""

PERMISSION_TIERS = {
    "A": "Free access and explicitly reusable",
    "B": "Open licence permitting commercial AI ingestion",
    "C": "Free to read, reuse permission unclear",
    "D": "Permission required",
    "E": "Not permitted",
    "UNASSESSED": "Candidate listed but licence not yet assessed",
}
DOWNLOADABLE_TIERS = ("A", "B")

# access_class is DERIVED from permission_status + verification. It keeps
# free-to-read material strictly separate from commercially reusable material.
ACCESS_CLASSES = (
    "reusable",            # tier A/B, licence verified with evidence
    "free_to_read_only",   # tier C
    "permission_required", # tier D
    "not_permitted",       # tier E
    "unassessed",
)

# slug -> (label, classification). Classification is its own axis so that
# ophthalmology, optometry, dietetics and general medicine are never merged.
PROFESSIONS = {
    "general_physician": ("General Physician / MBBS Doctor", "general_medicine"),
    "specialist_doctor": ("Specialist Doctor", "specialist_medicine"),
    "ophthalmologist": ("Ophthalmologist", "ophthalmology"),
    "optometrist": ("Optometrist", "optometry"),
    "dietitian": ("Dietitian", "dietetics"),
    "clinical_nutritionist": ("Clinical Nutritionist", "clinical_nutrition"),
    "dentist": ("Dentist", "dentistry"),
    "nurse": ("Nurse", "nursing"),
    "physiotherapist": ("Physiotherapist", "physiotherapy"),
    "pharmacist": ("Pharmacist", "pharmacy"),
}
SHARED_PROFESSION = "shared"
PROFESSION_SLUGS = tuple(PROFESSIONS) + (SHARED_PROFESSION,)
CLASSIFICATIONS = tuple(v[1] for v in PROFESSIONS.values()) + ("shared",)

RESOURCE_TYPES = (
    "textbook", "guideline", "curriculum", "dataset",
    "educational_page", "drug_label", "research_article", "other",
)
CLINICAL_REVIEW_STATUSES = ("not_reviewed", "in_review", "reviewed", "rejected")
DOWNLOAD_STATUSES = (
    "not_downloaded", "downloaded", "failed", "blocked_policy",
    "duplicate", "checksum_mismatch", "invalid_file", "refused_overwrite",
)
INGESTION_STATUSES = ("not_ingested", "ingested", "failed")

GUIDANCE_NOTICE = (
    "Retrieved from a source that passed source, licence and clinical review gates. "
    "This is reference material with citations, not a diagnosis or treatment order; "
    "clinical decisions remain with a licensed clinician."
)
