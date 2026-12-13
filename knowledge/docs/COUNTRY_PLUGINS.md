# Adding a country (no core changes)
Create `src/neuronox_knowledge/countries/germany.py`:
```python
from .base import CountryPlugin
PLUGIN = CountryPlugin(key="Germany", name="Germany", iso_code="DE", default_languages=("de", "en"))
```
It is auto-discovered. External packages can instead expose a `CountryPlugin` through the
`neuronox_knowledge.countries` entry-point group. Then add `knowledge/Germany/` and catalogue entries with `"country": "Germany"`.
`CountryPlugin.validate_source()` may add country-specific checks. `tests/test_db_and_plugins.py` proves a new country can be
registered and used without touching core modules. Plugin `references` / `reference_subjects` are indicative pointers to be
checked against current official publications (e.g. NMC for India), not licensed content.
