from __future__ import annotations
from importlib import resources
from typing import Any, Dict

import yaml

_bundles: Dict[str, Dict[str, Any]] = {}

def _load_locale(name: str) -> Dict[str, Any]:
    """Load a locale YAML file and return its contents as a dictionary."""
    with resources.files(__package__).joinpath(f"{name}.yml").open("rb") as f:
        return yaml.safe_load(f) or {}

def t(lang: str, key: str, **kwargs: Any) -> str:
    """
    Get a translation.
    
    Args:
        lang: Language code (ru, en, etc.)
        key: Key in the format "section.subsection.key"
        **kwargs: Parameters for formatting {name}
    
    Returns:
        Translated string or key if not found
    
    Examples:
        >>> t("ru", "mentor.menu.title")
        'Меню ментора'
        
        >>> t("ru", "messages.welcome", name="Иван")
        'Привет, Иван!'
    """
    # Lazy load locale bundles
    if not _bundles:
        _bundles["ru"] = _load_locale("ru")
        _bundles["en"] = _load_locale("en")
    
    # Get bundle for the language (fallback to English)
    bundle = _bundles.get(lang) or _bundles["en"]
    
    # Navigate through the nested structure
    node: Any = bundle
    for part in key.split('.'):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return key  # Return key if not found
    
    # Format and return
    if isinstance(node, str):
        try:
            return node.format(**kwargs)
        except Exception:
            return node
    
    return key