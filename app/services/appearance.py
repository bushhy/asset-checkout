from __future__ import annotations

from ..models import Site


COLOR_THEMES = {
    "forest": "Forest",
    "graphite": "Graphite",
    "clay": "Warm clay",
}
CONTENT_WIDTHS = {
    "standard": "Standard",
    "compact": "Compact",
    "wide": "Wide",
}
INTERFACE_DENSITIES = {
    "comfortable": "Comfortable",
    "compact": "Compact",
}
DEFAULT_APPEARANCE = {
    "color_theme": "forest",
    "content_width": "standard",
    "interface_density": "comfortable",
}


def get_site_appearance(site: Site | None = None) -> dict[str, str]:
    configured = ((site.settings or {}).get("appearance", {}) if site else {}) or {}
    return {
        "color_theme": (
            configured.get("color_theme")
            if configured.get("color_theme") in COLOR_THEMES
            else DEFAULT_APPEARANCE["color_theme"]
        ),
        "content_width": (
            configured.get("content_width")
            if configured.get("content_width") in CONTENT_WIDTHS
            else DEFAULT_APPEARANCE["content_width"]
        ),
        "interface_density": (
            configured.get("interface_density")
            if configured.get("interface_density") in INTERFACE_DENSITIES
            else DEFAULT_APPEARANCE["interface_density"]
        ),
    }


def validate_site_appearance(values) -> dict[str, str]:
    appearance = {
        "color_theme": values.get("color_theme", ""),
        "content_width": values.get("content_width", ""),
        "interface_density": values.get("interface_density", ""),
    }
    allowed = {
        "color_theme": COLOR_THEMES,
        "content_width": CONTENT_WIDTHS,
        "interface_density": INTERFACE_DENSITIES,
    }
    if any(value not in allowed[key] for key, value in appearance.items()):
        raise ValueError("Choose a valid appearance option.")
    return appearance
