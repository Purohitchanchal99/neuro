# Neuronox Step 4.6 — Country + profession knowledge map

## Added
- `profession_taxonomy.json`: country-first and profession-second taxonomy for India and the United States.
- Explicit distinction between ophthalmologist (medical doctor) and optometrist (separate profession).
- Explicit credential separation for Indian dietitian/nutritionist roles and US Registered Dietitian Nutritionist (RDN).
- `SOURCE_LINKS_AND_RIGHTS.md`: first-wave free official access/download links, with AI/RAG rights status separated from download availability.
- Added OphthoBook and Webvision as ophthalmology candidates in `knowledge/catalog.json`; neither is marked eligible for ingestion.

## Rights decision
- USDA FoodData Central Foundation Foods remains the only Step 4.5 catalogue item explicitly cleared as CC0 for commercial use and AI ingestion.
- The cloud download attempt failed; the dataset is not stored in this ZIP and is not claimed as downloaded.
- OpenStax, NMC, NCAHP, IGNOU, ICMR-NIN, OphthoBook and Webvision are link-only or permission/review pending as documented.

## Verification
- `python -m unittest discover -s tests -q`: **261 passed, 0 failed**.
- `python -m py_compile *.py`: passed.
- `python source_catalog.py eligible`: exactly one rights-cleared catalogue item (USDA Foundation Foods); it has not yet been downloaded.
- JSON files parsed successfully.
- No clinical validation or live model validation is implied.
