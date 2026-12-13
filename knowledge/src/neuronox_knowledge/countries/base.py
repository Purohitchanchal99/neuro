"""Country plugin contract.

Adding a country = adding ONE module that exposes `PLUGIN` (or registering a plugin from an
external package via the `neuronox_knowledge.countries` entry-point group). No core code changes.
"""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class CountryPlugin:
    key: str                      # value used in the `country` field and as folder name, e.g. "India"
    name: str
    iso_code: str                 # "IN", "US", "ZZ" for Shared
    default_languages: tuple = ("en",)
    # profession slug -> informational list of regulator / curriculum / accreditation references.
    # These are INDICATIVE pointers for humans, not verified facts or licensed content.
    references: dict = field(default_factory=dict)
    reference_subjects: dict = field(default_factory=dict)  # profession slug -> [subject, ...]
    notes: str = ""

    def storage_dir(self, knowledge_root, profession, source_id):
        return Path(knowledge_root) / self.key / profession / source_id

    def validate_source(self, source):
        """Optional country-specific checks. Return a list of error strings."""
        return []


_REGISTRY = {}


def register(plugin, replace=False):
    if plugin.key in _REGISTRY and not replace:
        raise ValueError(f"country plugin '{plugin.key}' already registered")
    _REGISTRY[plugin.key] = plugin


def unregister(key):
    _REGISTRY.pop(key, None)


def _discover():
    import importlib
    import pkgutil
    from . import __path__ as pkg_path
    for mod in pkgutil.iter_modules(pkg_path):
        if mod.name == "base":
            continue
        module = importlib.import_module(f"{__package__}.{mod.name}")
        plugin = getattr(module, "PLUGIN", None)
        if plugin is not None and plugin.key not in _REGISTRY:
            register(plugin)
    try:
        from importlib.metadata import entry_points
        for ep in entry_points(group="neuronox_knowledge.countries"):
            plugin = ep.load()
            if plugin.key not in _REGISTRY:
                register(plugin)
    except Exception:
        pass


def all_plugins():
    _discover()
    return dict(_REGISTRY)


def get_plugin(key):
    return all_plugins().get(key)
