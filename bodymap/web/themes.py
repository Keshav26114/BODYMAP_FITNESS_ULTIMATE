"""Colour palettes members can pick. accent = primary, accent2 = secondary."""

PALETTES = {
    "ember": {"name": "Ember", "accent": "#E8380D", "accent2": "#2563EB"},
    "ocean": {"name": "Ocean", "accent": "#0A7CFF", "accent2": "#14B8A6"},
    "forest": {"name": "Forest", "accent": "#15803D", "accent2": "#CA8A04"},
    "grape": {"name": "Grape", "accent": "#7C3AED", "accent2": "#DB2777"},
    "sunset": {"name": "Sunset", "accent": "#EA580C", "accent2": "#9333EA"},
    "mono": {"name": "Graphite", "accent": "#27272A", "accent2": "#E8380D"},
}
MODES = ("system", "light", "dark")
FONT_SIZES = ("small", "medium", "large")


def resolve(site, prefs):
    """Merge the site default with a member's own choices (member wins)."""
    prefs = prefs or {}
    key = prefs.get("palette") if prefs.get("palette") in PALETTES else site.get("palette", "ember")
    key = key if key in PALETTES else "ember"
    mode = prefs.get("mode") if prefs.get("mode") in MODES else site.get("mode", "system")
    size = (
        prefs.get("font_size")
        if prefs.get("font_size") in FONT_SIZES
        else site.get("font_size", "medium")
    )
    return {
        "key": key,
        **PALETTES[key],
        "mode": mode,
        "font_size": size,
        "reduce_motion": bool(prefs.get("reduce_motion")),
        "dark": mode == "dark",
    }
