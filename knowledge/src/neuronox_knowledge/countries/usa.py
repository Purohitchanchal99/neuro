from .base import CountryPlugin

PLUGIN = CountryPlugin(
    key="USA",
    name="United States of America",
    iso_code="US",
    default_languages=("en",),
    references={
        "general_physician": ["LCME (MD accreditation)", "AAMC", "ACGME (residency)"],
        "specialist_doctor": ["ACGME specialty requirements"],
        "ophthalmologist": ["ACGME ophthalmology requirements"],
        "optometrist": ["ACOE (Accreditation Council on Optometric Education)"],
        "dietitian": ["ACEND (Accreditation Council for Education in Nutrition and Dietetics)"],
        "dentist": ["CODA (Commission on Dental Accreditation)"],
        "nurse": ["CCNE", "ACEN"],
        "physiotherapist": ["CAPTE"],
        "pharmacist": ["ACPE"],
    },
    notes="References are indicative pointers, not verified or licensed content.",
)
