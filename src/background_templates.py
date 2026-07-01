from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote


PROJECT_SETTINGS_PATH = Path("output/project_settings.json")
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

TEMPLATE_ROOTS = {
    "shorts": [Path("assets/templates/shorts")],
    "full_sermon": [Path("assets/templates/full_sermon")],
}

_DEFAULT_SELECTIONS = {
    "shorts": "shorts_midnight",
    "full_sermon": "full_sermon_1",
}

_SCOPE_DEFAULT_PALETTES = {
    "shorts": "shorts_midnight",
    "full_sermon": "full_sermon_1",
}

_TEMPLATE_ALIASES = {
    "shorts_dark": "shorts_midnight",
    "shorts_classic": "shorts_midnight",
    "full_sermon_dark": "full_sermon_1",
    "full_sermon_classic": "full_sermon_1",
    "full_sermon_midnight": "full_sermon_1",
    "full_sermon_warm": "full_sermon_2",
    "full_sermon_light": "full_sermon_3",
}

_PALETTES = {
    "shorts_midnight": {
        "top": (7, 25, 39),
        "mid": (43, 76, 86),
        "bottom": (235, 218, 184),
        "mark": (235, 245, 248, 42),
        "logo_fill": (245, 247, 250),
        "logo_accent": (205, 169, 96),
        "title_fill": (250, 247, 238),
        "shadow_fill": (20, 31, 45),
        "passage_fill": (218, 184, 117),
        "footer_fill": (235, 238, 242),
        "cross_fill": (198, 157, 80),
        "divider_fill": (205, 169, 96),
        "title_stroke": (16, 23, 34),
    },
    "shorts_warm": {
        "top": (16, 30, 42),
        "mid": (56, 84, 92),
        "bottom": (240, 229, 205),
        "mark": (232, 242, 245, 38),
        "logo_fill": (246, 246, 240),
        "logo_accent": (208, 170, 101),
        "title_fill": (250, 248, 242),
        "shadow_fill": (20, 31, 45),
        "passage_fill": (226, 194, 132),
        "footer_fill": (236, 239, 243),
        "cross_fill": (201, 162, 86),
        "divider_fill": (213, 176, 103),
        "title_stroke": (17, 25, 36),
    },
    "shorts_light": {
        "top": (228, 222, 210),
        "mid": (188, 203, 206),
        "bottom": (249, 246, 238),
        "mark": (255, 255, 255, 54),
        "logo_fill": (46, 58, 72),
        "logo_accent": (194, 156, 86),
        "title_fill": (36, 46, 59),
        "shadow_fill": (255, 255, 255),
        "passage_fill": (72, 87, 103),
        "footer_fill": (74, 85, 96),
        "cross_fill": (186, 150, 84),
        "divider_fill": (182, 150, 88),
        "title_stroke": (255, 255, 255),
    },
    "full_sermon_1": {
        "top": (7, 25, 39),
        "mid": (45, 80, 88),
        "bottom": (214, 198, 166),
        "mark": (235, 245, 248, 34),
        "logo_fill": (245, 247, 250),
        "logo_accent": (205, 169, 96),
        "title_fill": (250, 247, 238),
        "shadow_fill": (18, 32, 44),
        "passage_fill": (221, 187, 117),
        "footer_fill": (180, 191, 204),
        "cross_fill": (205, 169, 96),
        "divider_fill": (205, 169, 96),
        "title_stroke": (16, 24, 35),
    },
    "full_sermon_2": {
        "top": (14, 31, 44),
        "mid": (57, 86, 95),
        "bottom": (239, 225, 198),
        "mark": (235, 245, 248, 32),
        "logo_fill": (245, 247, 250),
        "logo_accent": (208, 172, 109),
        "title_fill": (249, 248, 242),
        "shadow_fill": (18, 30, 41),
        "passage_fill": (231, 201, 145),
        "footer_fill": (189, 197, 204),
        "cross_fill": (208, 172, 109),
        "divider_fill": (212, 179, 108),
        "title_stroke": (18, 29, 41),
    },
    "full_sermon_3": {
        "top": (233, 230, 221),
        "mid": (191, 205, 208),
        "bottom": (250, 248, 243),
        "mark": (255, 255, 255, 58),
        "logo_fill": (45, 56, 70),
        "logo_accent": (191, 153, 86),
        "title_fill": (36, 46, 59),
        "shadow_fill": (255, 255, 255),
        "passage_fill": (67, 81, 95),
        "footer_fill": (76, 88, 100),
        "cross_fill": (188, 150, 84),
        "divider_fill": (185, 151, 88),
        "title_stroke": (255, 255, 255),
    },
    "full_sermon_4": {
        "top": (13, 27, 43),
        "mid": (51, 82, 94),
        "bottom": (226, 214, 192),
        "mark": (235, 245, 248, 32),
        "logo_fill": (245, 247, 250),
        "logo_accent": (208, 172, 109),
        "title_fill": (250, 247, 238),
        "shadow_fill": (18, 30, 41),
        "passage_fill": (223, 193, 136),
        "footer_fill": (194, 201, 206),
        "cross_fill": (208, 172, 109),
        "divider_fill": (208, 172, 109),
        "title_stroke": (18, 29, 41),
    },
    "full_sermon_5": {
        "top": (228, 223, 214),
        "mid": (182, 197, 201),
        "bottom": (250, 248, 244),
        "mark": (255, 255, 255, 54),
        "logo_fill": (45, 56, 70),
        "logo_accent": (191, 153, 86),
        "title_fill": (36, 46, 59),
        "shadow_fill": (255, 255, 255),
        "passage_fill": (67, 81, 95),
        "footer_fill": (76, 88, 100),
        "cross_fill": (188, 150, 84),
        "divider_fill": (185, 151, 88),
        "title_stroke": (255, 255, 255),
    },
}


def background_template_options(scope: str) -> list[dict[str, str]]:
    options = []
    for path in discover_template_files(scope):
        rel = path.relative_to(Path(".")).as_posix()
        options.append(
            {
                "value": template_value(scope, path),
                "label": template_label(path),
                "description": template_description(scope, path),
                "preview": rel,
                "preview_url": f"/media/{quote(rel)}",
            }
        )
    return options


def background_template_source_path(scope: str, template_name: str | None) -> Path | None:
    normalized = normalize_template_name(scope, template_name)
    for option in background_template_options(scope):
        if option.get("value") == normalized:
            preview = str(option.get("preview", "")).strip()
            return Path(preview) if preview else None
    return None


def normalize_template_name(scope: str, template_name: str | None) -> str:
    discovered = background_template_options(scope)
    discovered_values = [str(option.get("value", "")) for option in discovered if option.get("value")]
    if not template_name:
        if discovered_values:
            return discovered_values[0]
        return _DEFAULT_SELECTIONS.get(scope, "")
    normalized = _TEMPLATE_ALIASES.get(template_name, template_name)
    if normalized in discovered_values:
        return normalized
    number_match = re.search(r"(\d+)$", normalized)
    if number_match and discovered_values:
        index = int(number_match.group(1)) - 1
        if 0 <= index < len(discovered_values):
            return discovered_values[index]
    if normalized in _PALETTES and normalized.startswith(scope):
        if discovered_values:
            return discovered_values[0]
        return normalized
    if discovered_values:
        return discovered_values[0]
    return _DEFAULT_SELECTIONS.get(scope, "")


def background_template_palette(scope: str, template_name: str | None) -> dict[str, Any]:
    normalized = normalize_template_name(scope, template_name)
    palette_key = normalized if normalized in _PALETTES else _SCOPE_DEFAULT_PALETTES.get(scope, "")
    if palette_key not in _PALETTES:
        palette_key = _DEFAULT_SELECTIONS.get(scope, "")
    return dict(_PALETTES[palette_key])


def default_project_settings(config: dict[str, Any] | None = None) -> dict[str, Any]:
    config = config or {}
    shorts = config.get("shorts", {})
    full_sermon = config.get("full_sermon", {})
    return {
        "shorts": {
            "background_template": normalize_template_name(
                "shorts",
                str(shorts.get("background_template", "")),
            )
        },
        "full_sermon": {
            "background_template": normalize_template_name(
                "full_sermon",
                str(full_sermon.get("background_template", "")),
            )
        },
    }


def discover_template_files(scope: str) -> list[Path]:
    discovered: list[Path] = []
    seen: set[Path] = set()
    for root in TEMPLATE_ROOTS.get(scope, []):
        if not root.exists():
            continue
        for path in sorted(root.iterdir()):
            if not path.is_file() or path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            discovered.append(path)
    return discovered


def template_value(scope: str, path: Path) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", path.stem.lower()).strip("_")
    if not slug:
        slug = path.stem.lower().strip() or "template"
    if not slug.startswith(scope):
        slug = f"{scope}_{slug}"
    return slug


def template_label(path: Path) -> str:
    stem = path.stem.replace("_", " ").replace("-", " ").strip()
    stem = re.sub(r"\s+", " ", stem)
    match = re.search(r"(\d+)$", stem)
    if match and "template" in stem.lower():
        return f"Template {match.group(1)}"
    return stem.title()


def template_description(scope: str, path: Path) -> str:
    if scope == "full_sermon":
        return "Full sermon title slide template."
    if scope == "shorts":
        return "Shorts title slide template."
    return "Template."


def load_project_settings(config: dict[str, Any] | None = None) -> dict[str, Any]:
    settings = default_project_settings(config)
    if not PROJECT_SETTINGS_PATH.exists():
        save_project_settings(settings)
        return settings
    raw = json.loads(PROJECT_SETTINGS_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        save_project_settings(settings)
        return settings
    for scope in ("shorts", "full_sermon"):
        scope_value = raw.get(scope, {})
        if not isinstance(scope_value, dict):
            continue
        template = normalize_template_name(
            scope,
            str(scope_value.get("background_template", "")),
        )
        settings.setdefault(scope, {})["background_template"] = template
    save_project_settings(settings)
    return settings


def save_project_settings(settings: dict[str, Any]) -> None:
    PROJECT_SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROJECT_SETTINGS_PATH.write_text(
        json.dumps(settings, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def update_project_setting(
    scope: str,
    key: str,
    value: str,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = load_project_settings(config)
    settings.setdefault(scope, {})[key] = value
    if key == "background_template":
        settings[scope][key] = normalize_template_name(scope, value)
    save_project_settings(settings)
    return settings
