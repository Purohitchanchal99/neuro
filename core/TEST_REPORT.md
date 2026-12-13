# Neuronox Step 4.5 test report

## Automated checks

- `python -m unittest discover -s tests -q` — **261 passed, 0 failed**.
- `python -m py_compile *.py` — passed.
- `python source_catalog.py list` — 17 unique catalogue entries loaded across the US and India packs.
- `python source_catalog.py eligible` — one resource currently rights-cleared at catalogue level: USDA FoodData Central Foundation Foods (CC0). This does not mean it has been downloaded, parsed or clinically validated.
- ZIP extraction tests include path traversal rejection.
- Model-provider tests mock HTTP responses; no real Ollama or OpenAI API call was made.

## Step 4.5 additions

- Country-wise source discovery catalogue for US and India.
- NMC MBBS 2024 phase/subject map and an India dietetics subject taxonomy.
- Separate explicit AI/LLM-ingestion rights gate in `source_registry.py`; unknown or permission-required sources cannot be indexed.
- Guarded public dataset downloader for rights-cleared sources, including size and ZIP path checks.
- Replaceable Ollama/OpenAI model adapters; Ollama remains default. External model use is disabled unless explicitly enabled; patient memory is withheld from external models by default.

## Not done / not claimed

- No textbook or Indian clinical guideline PDFs were downloaded or added to the RAG index in this build.
- The USDA dataset download was not completed in the cloud environment; only its official download URL/licence was catalogued and the downloader was mock-tested.
- No written permissions were obtained from OpenStax, NIN, NMC, UGC or IGNOU.
- No live Ollama inference, live OpenAI API request, embeddings/index build, browser/device run or clinical evaluation was performed.
- No clinician has validated the subject taxonomy or any generated patient answer.
- This is not production-ready and must not be used with real patient data.
