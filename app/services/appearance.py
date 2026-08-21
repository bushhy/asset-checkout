from __future__ import annotations

import re

from ..models import Site


HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
PALETTE_COLORS = {
    "forest": {
        "primary_color": "#215b49",
        "accent_color": "#b08b46",
        "header_color": "#17241f",
    },
    "graphite": {
        "primary_color": "#414b44",
        "accent_color": "#9b7440",
        "header_color": "#1d211e",
    },
    "clay": {
        "primary_color": "#7b4636",
        "accent_color": "#b07940",
        "header_color": "#332923",
    },
}
COLOR_THEMES = {
    "forest": "Forest",
    "graphite": "Graphite",
    "clay": "Warm clay",
    "custom": "Custom colors",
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
CORNER_STYLES = {
    "square": "Square",
    "subtle": "Subtle",
    "rounded": "Rounded",
}
TYPE_SCALES = {
    "small": "Small",
    "standard": "Standard",
    "large": "Large",
}
SURFACE_STYLES = {
    "flat": "Flat",
    "bordered": "Bordered",
    "elevated": "Elevated",
}
KIOSK_LAYOUTS = {
    "focused": "Focused",
    "split": "Split screen",
}
DEFAULT_APPEARANCE = {
    "color_theme": "forest",
    "content_width": "standard",
    "interface_density": "comfortable",
    "corner_style": "subtle",
    "type_scale": "standard",
    "surface_style": "bordered",
    "kiosk_layout": "focused",
    **PALETTE_COLORS["forest"],
}
CHOICE_FIELDS = {
    "color_theme": COLOR_THEMES,
    "content_width": CONTENT_WIDTHS,
    "interface_density": INTERFACE_DENSITIES,
    "corner_style": CORNER_STYLES,
    "type_scale": TYPE_SCALES,
    "surface_style": SURFACE_STYLES,
    "kiosk_layout": KIOSK_LAYOUTS,
}
COLOR_FIELDS = ("primary_color", "accent_color", "header_color")


def _normalized_color(value: str, fallback: str) -> str:
    color = (value or "").strip().lower()
    return color if HEX_COLOR.fullmatch(color) else fallback


def _rgb(color: str) -> tuple[int, int, int]:
    return tuple(int(color[index : index + 2], 16) for index in (1, 3, 5))


def _relative_luminance(color: str) -> float:
    channels = []
    for channel in _rgb(color):
        normalized = channel / 255
        channels.append(
            normalized / 12.92
            if normalized <= 0.04045
            else ((normalized + 0.055) / 1.055) ** 2.4
        )
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _contrast_ratio(first: str, second: str = "#ffffff") -> float:
    lighter, darker = sorted(
        (_relative_luminance(first), _relative_luminance(second)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def _shade(color: str, factor: float) -> str:
    values = [round(channel * factor) for channel in _rgb(color)]
    return "#" + "".join(f"{max(0, min(value, 255)):02x}" for value in values)


def get_site_appearance(site: Site | None = None) -> dict[str, str]:
    configured = ((site.settings or {}).get("appearance", {}) if site else {}) or {}
    appearance = {
        key: (
            configured.get(key)
            if configured.get(key) in options
            else DEFAULT_APPEARANCE[key]
        )
        for key, options in CHOICE_FIELDS.items()
    }
    palette_name = (
        appearance["color_theme"]
        if appearance["color_theme"] in PALETTE_COLORS
        else "forest"
    )
    palette = PALETTE_COLORS[palette_name]
    for key in COLOR_FIELDS:
        appearance[key] = _normalized_color(configured.get(key, ""), palette[key])

    appearance["custom_style"] = ""
    if appearance["color_theme"] == "custom":
        primary = appearance["primary_color"]
        header = appearance["header_color"]
        appearance["custom_style"] = "; ".join(
            (
                f"--primary: {primary}",
                f"--primary-hover: {_shade(primary, 0.78)}",
                f"--focus: {primary}",
                f"--site-link: {primary}",
                f"--accent: {appearance['accent_color']}",
                f"--header: {header}",
                f"--header-border: {_shade(header, 1.55)}",
                f"--header-hover: {_shade(header, 1.35)}",
                f"--kiosk-focus: {primary}",
            )
        )
    return appearance


def validate_site_appearance(values) -> dict[str, str]:
    appearance = {
        key: values.get(key, DEFAULT_APPEARANCE[key]) for key in CHOICE_FIELDS
    }
    if any(value not in CHOICE_FIELDS[key] for key, value in appearance.items()):
        raise ValueError("Choose a valid design option.")

    palette_name = (
        appearance["color_theme"]
        if appearance["color_theme"] in PALETTE_COLORS
        else "forest"
    )
    palette = PALETTE_COLORS[palette_name]
    for key in COLOR_FIELDS:
        color = (values.get(key) or palette[key]).strip().lower()
        if not HEX_COLOR.fullmatch(color):
            raise ValueError("Custom colors must use six-digit hexadecimal values.")
        appearance[key] = color

    if appearance["color_theme"] == "custom":
        contrast_requirements = {
            "primary_color": (4.5, "Primary color"),
            "header_color": (4.5, "Header color"),
            "accent_color": (3.0, "Accent color"),
        }
        for key, (minimum, label) in contrast_requirements.items():
            if _contrast_ratio(appearance[key]) < minimum:
                raise ValueError(
                    f"{label} needs more contrast against a light background."
                )
    return appearance
