"""NPCGE — Engineering Intent Parser.

Deterministic natural-language extraction for the Level-1 supported pattern
space (parametric rectangular plates with hole patterns). LLM-based intent
understanding for arbitrary requests is DEFERRED and labeled as such; this
parser never invents dimensions — missing requirements are reported.
"""

from __future__ import annotations

import json
import re
from typing import Any

_MM_PATTERNS = {
    "length_mm": [r"(\d+(?:\.\d+)?)\s*mm\s*long", r"long[:\s]+(\d+(?:\.\d+)?)\s*mm",
                  r"(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*mm"],
    "width_mm": [r"(\d+(?:\.\d+)?)\s*mm\s*wide", r"wide[:\s]+(\d+(?:\.\d+)?)\s*mm"],
    "thickness_mm": [r"(\d+(?:\.\d+)?)\s*mm\s*thick", r"thick(?:ness)?[:\s]+(\d+(?:\.\d+)?)\s*mm"],
    "holeDiameter_mm": [r"(\d+(?:\.\d+)?)\s*mm(?=[\w\s-]{0,20}hole)",
                        r"hole[s]?\s+(?:of\s+)?(\d+(?:\.\d+)?)\s*mm"],
    "holePitchX_mm": [r"(\d+(?:\.\d+)?)\s*mm\s*spacing\s+in\s+x", r"(\d+(?:\.\d+)?)\s*(?:by|\*)\s*(\d+(?:\.\d+)?)\s*mm\s*(?:mounting\s*)?pattern"],
    "holePitchY_mm": [r"(\d+(?:\.\d+)?)\s*mm\s*spacing\s+in\s+y"],
}
_HOLE_COUNT = re.compile(r"(\d+|four|two|three|six|eight)\s+\d+(?:\.\d+)?\s*mm\s*.*?hol", re.I)
_WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8}


def _first_match(text: str, patterns: list[str]) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.I)
        if match:
            # the LAST group that parses as a number wins (composite patterns)
            for group in reversed(match.groups()):
                if group is not None:
                    try:
                        return float(group)
                    except ValueError:
                        continue
    return None


def parse_design_intent(request_text: str) -> dict[str, Any]:
    text = request_text or ""
    requirements: dict[str, Any] = {}
    for key, patterns in _MM_PATTERNS.items():
        value = _first_match(text, patterns)
        if value is not None:
            requirements[key] = value
    count_match = _HOLE_COUNT.search(text)
    if count_match:
        raw = count_match.group(1).lower()
        requirements["holeCount"] = _WORD_NUMBERS.get(raw, int(raw) if raw.isdigit() else None)
    if "hole" in text.lower() and "pitch" not in text.lower() \
            and "spacing" not in text.lower() and "pattern" not in text.lower():
        pass  # holes without a pattern: placement is planner-proposed (disclosed)
    if "make" in text.lower() and "editable" in text.lower():
        requirements["allDimensionsEditable"] = True
    if "plate" in text.lower():
        requirements["designType"] = "rectangular_plate"
    elif "bracket" in text.lower():
        requirements["designType"] = "mounting_bracket"

    missing: list[str] = []
    labels = {"length_mm": "length", "width_mm": "width", "thickness_mm": "thickness"}
    for key, label in labels.items():
        if key not in requirements:
            missing.append(f"plate {label} (mm) — required before meaningful construction")
    if "holeCount" in requirements and "holeDiameter_mm" not in requirements:
        missing.append("hole diameter (mm) — required for hole features")
    strategy = _detect_strategy(text, requirements)
    if strategy == "REVOLVED_SHAFT":
        requirements["sections"] = _extract_shaft_sections(text)
    return {
        "strategy": strategy,
        "designType": requirements.get("designType", "rectangular_plate"),
        "objective": "Create a native parametric Fusion design from the engineering request",
        "units": "mm",
        "requirements": requirements,
        "designVariables": sorted({k for k in requirements
                                   if k in ("length_mm", "width_mm", "thickness_mm",
                                            "holeDiameter_mm", "holePitchX_mm", "holePitchY_mm")}),
        "protectedInterfaces": ["base_mounting_face"],
        "unresolvedRequirements": missing,
        "missingInformation": missing,
        "parser": "deterministic-v1 (Level-1 pattern space; LLM intent understanding deferred)",
    }


# ----------------------------- V2: strategy detection + LLM structured intent

_SECTIONS_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*mm\s*diameter\s*(?:and|,)\s*(\d+(?:\.\d+)?)\s*mm\s*long", re.I)


def _detect_strategy(text: str, requirements: dict[str, Any]) -> str:
    lowered = text.lower()
    if _SECTIONS_RE.search(text):
        return "REVOLVED_SHAFT"
    if "flange" in lowered and ("bore" in lowered or "pitch circle" in lowered):
        return "CIRCULAR_FLANGE"
    if "bracket" in lowered and ("support" in lowered or "gusset" in lowered):
        return "EXTRUDED_BRACKET"
    return "PLATE_WITH_PATTERN"


def _extract_shaft_sections(text: str) -> list[dict[str, float]]:
    return [{"diameter_mm": float(d), "length_mm": float(l)}
            for d, l in _SECTIONS_RE.findall(text)]


def extract_intent_llm(request_text: str) -> dict[str, Any] | None:
    """Structured LLM intent extraction (spec §5): one call, schema-validated,
    one bounded correction round. Returns None when no LLM is configured or
    validation fails twice — the deterministic parser remains the fallback."""
    from . import llmsettings
    import httpx
    config = llmsettings.effective_config()
    if config is None:
        return None
    schema_hint = (
        'Reply with ONLY JSON: {"strategy": "PLATE_WITH_PATTERN|REVOLVED_SHAFT|'
        'CIRCULAR_FLANGE|EXTRUDED_BRACKET|UNSUPPORTED", "requirements": {numeric fields}, '
        '"sections": [{"diameter_mm": n, "length_mm": n}...], '
        '"missingInformation": [...], "assumptions": [...], '
        '"requirementSources": {"field": "USER_EXPLICIT|AI_PROPOSED|..."}}. '
        "Map every numeric requirement to a field ending in _mm. Never invent dimensions.")
    prompt = ("You are Forge CAD's engineering intent extractor. Convert the engineer's "
              "request into the JSON structure below. " + schema_hint
              + "\nRequest: " + request_text)
    for attempt in range(2):
        try:
            with httpx.Client(timeout=25) as client:
                response = client.post(
                    f"{config['base_url']}/chat/completions",
                    headers={"Authorization": f"Bearer {config['api_key']}"},
                    json={"model": config["model"],
                          "messages": [{"role": "user", "content": prompt}],
                          "temperature": 0.1})
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"].strip()
            content = content[content.find("{"):content.rfind("}") + 1]
            parsed = json.loads(content)
            if parsed.get("strategy") in {"PLATE_WITH_PATTERN", "REVOLVED_SHAFT",
                                          "CIRCULAR_FLANGE", "EXTRUDED_BRACKET", "UNSUPPORTED"}:
                parsed["intentSource"] = "LLM_STRUCTURED"
                return parsed
            prompt = (prompt + "\nPrevious reply was invalid: strategy missing or "
                      "unsupported. Reply again with ONLY the JSON structure.")
        except Exception:  # noqa: BLE001 - LLM unavailable → deterministic fallback
            return None
    return None