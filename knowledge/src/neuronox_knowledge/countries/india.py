from .base import CountryPlugin

PLUGIN = CountryPlugin(
    key="India",
    name="India",
    iso_code="IN",
    default_languages=("en",),
    references={
        "general_physician": ["National Medical Commission (NMC) MBBS curriculum / CBME competencies"],
        "specialist_doctor": ["National Medical Commission (NMC) postgraduate curriculum"],
        "dentist": ["Dental Council of India (BDS)"],
        "nurse": ["Indian Nursing Council"],
        "pharmacist": ["Pharmacy Council of India"],
        "optometrist": ["National Commission for Allied and Healthcare Professions (NCAHP)"],
        "physiotherapist": ["National Commission for Allied and Healthcare Professions (NCAHP)"],
        "dietitian": ["National Commission for Allied and Healthcare Professions (NCAHP)"],
        "clinical_nutritionist": ["National Commission for Allied and Healthcare Professions (NCAHP)"],
        "ophthalmologist": ["National Medical Commission (NMC) postgraduate curriculum"],
    },
    # INDICATIVE list of MBBS subjects, to be checked against the current NMC document.
    reference_subjects={
        "general_physician": [
            "Anatomy", "Physiology", "Biochemistry", "Pathology", "Pharmacology", "Microbiology",
            "Forensic Medicine and Toxicology", "Community Medicine", "General Medicine",
            "General Surgery", "Obstetrics and Gynaecology", "Paediatrics", "Orthopaedics",
            "Ophthalmology", "Otorhinolaryngology", "Dermatology", "Psychiatry",
            "Anaesthesiology", "Radiodiagnosis",
        ],
    },
    notes="References are indicative pointers, not verified or licensed content.",
)
