# Neuronox medical knowledge library — acquisition and governance plan

## Purpose

Build a country-aware, subject-wise, versioned medical knowledge repository. The repository is distinct from the language model. It contains only content that Neuronox is entitled to store and process, with provenance and review metadata. The model answers from approved retrieved evidence; clinicians supervise clinical workflows.

## Country packs in this build

### United States / international reference pack

- OpenStax: Anatomy and Physiology 2e, Biology 2e, Microbiology, Chemistry 2e.
- NCBI Bookshelf: title-by-title review only; some U.S. government works are public domain, while other works are copyrighted. Do not crawl Bookshelf; automated downloads are restricted to designated services and subsets.
- PubMed Central Open Access Subset: research articles, not textbooks. Article-level licence filtering is mandatory; bulk retrieval must use NCBI's approved services.
- USDA FoodData Central Foundation Foods: CC0 public-domain nutrition dataset. This is a supplementary food-composition reference, not a replacement for Indian food tables.

### India pack

- NMC CBME 2024 curriculum map, with MBBS phases and subjects.
- NCAHP-approved Nutrition and Dietetics curriculum notice (2025; mandatory implementation from academic session 2026-27).
- NCAHP Act 2021 Nutrition Science Professional category (Dietician and Nutritionist).
- Indian Dietetic Association Registered Dietitian pathway (professional credential; distinguish from statutory registration).
- UGC Home Science LOCF (2020) dietetics and therapeutic-nutrition curriculum map.
- IGNOU eGyanKosh Food Science/Food Safety and Nutrition course resources, subject to item-level rights verification.
- ICMR-NIN Dietary Guidelines 2024, IFCT 2017, NVIF and RDA/EAR resources, recorded as permission-required until NIN grants appropriate written permission.

## India MBBS subject folders

The catalogue defines phase folders for Anatomy, Physiology, Biochemistry, Pathology, Microbiology, Pharmacology, Forensic Medicine and Toxicology, Community Medicine, Medicine and allied subjects, Surgery and allied subjects, Paediatrics, Obstetrics and Gynaecology, ENT, Ophthalmology, Dermatology, Psychiatry, Orthopaedics, Radiodiagnosis and Anaesthesiology, plus AETCOM and clinical postings.

This is a curriculum navigation taxonomy based on NMC CBME 2024, not a claim that all subject textbooks are open-licensed. Each textbook needs separate rights and edition review.

## Dietitian / nutritionist subject folders

The initial India taxonomy covers Human Nutrition, Food Science and Safety, Nutritional Biochemistry, Life-Cycle Nutrition, Nutrition Assessment, Community/Public Health Nutrition, Dietetics and Counselling, Therapeutic Diets, Medical Nutrition Therapy, Hospital Food Service, Clinical Nutrition, Menu Planning, Research/Epidemiology, Ethics and supervised practice.

This is a product taxonomy assembled from NCAHP, UGC and IGNOU curriculum resources, not a replacement for the official detailed NCAHP curriculum. NCAHP approved the Nutrition and Dietetics curriculum in its 24 April 2025 notice, with mandatory implementation from 2026-27. The IDA Registered Dietitian credential is a separate professional-body pathway; do not conflate it with statutory NCAHP registration. An Indian registered dietitian and nutrition academic must validate this taxonomy.

## Dietitian professional pathway references (India)

The NCAHP Act, 2021 schedule identifies Dietician (including Clinical Dietician and Food Service Dietician) and Nutritionist (including Public Health and Sports Nutritionist) under Nutrition Science Professional. NCAHP approved a Nutrition and Dietetics curriculum in its 24 April 2025 notice, with mandatory implementation from academic session 2026-27. IDA separately describes a Registered Dietitian examination/credential involving relevant graduate/postgraduate study, supervised hospital internship and an RD Board examination. These are distinct regulatory/professional pathways; confirm current recognised qualifications and registration rules before using titles or representing a clinician as registered.

## Rights and review gates

1. Public availability is not a licence.
2. Free download is not permission for commercial use or LLM/RAG ingestion.
3. Record exact title, edition, publisher, URL, licence text, commercial-use rights, AI-ingestion permission, permission evidence, jurisdiction and version.
4. A file is indexed only after commercial rights are confirmed, explicit AI/LLM ingestion rights are granted, a qualified reviewer approves that exact file hash, and the source has not changed.
5. For PMC, check the individual article licence and use only approved retrieval services.
6. For NCBI Bookshelf, check the copyright notice for each book; no systematic crawling.
7. For OpenStax Anatomy and Physiology, the book's own footer specifically prohibits LLM/generative-AI ingestion without prior written permission, notwithstanding the stated Creative Commons text licence. Obtain written permission before ingestion.
8. NIN Dietary Guidelines 2024 explicitly requires prior written permission for electronic storage/reproduction to create a product.
9. Maintain a source change log and re-review changed editions/files.

## Clinical governance

- Separate educational textbook material from current clinical guidelines and protocols.
- Each clinical source needs specialty review, effective date, jurisdiction, evidence quality and supersession status.
- Patient-facing claims must cite source/page and be evaluated by clinicians.
- Textbooks alone are not sufficient for emergency treatment or current prescribing; use current, jurisdiction-specific, clinician-approved protocols.
- No autonomous diagnosis, prescribing or dosing in this MVP. Emergency flows prioritize emergency services and clinician/dispatcher-approved first aid.

## Next work

1. Secure written AI-ingestion permissions from OpenStax and ICMR-NIN where desired.
2. Identify title-level public-domain or commercial-AI-compatible NCBI Bookshelf books and retrieve only via permitted service.
3. Expand country packs subject-by-subject with verified open textbooks and clinician-authored material.
4. Build a separate structured nutrition-data importer for USDA CC0 and an original Indian food/recipe/portion database reviewed by dietitians.
5. Add specialty/jurisdiction/effective-date filters, citation-grounding and abstention evaluation to RAG.
