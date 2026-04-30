#!/usr/bin/env python3
"""
Quick validation script for skills.

Validates SKILL.md frontmatter and, when present, agents/openai.yaml.
"""

import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from skill_yaml import NestedValue, YamlParseError, load_frontmatter as parse_frontmatter_file, load_openai_sections

MAX_SKILL_NAME_LENGTH = 64
MAX_DESCRIPTION_LENGTH = 1024
MIN_SHORT_DESCRIPTION_LENGTH = 25
MAX_SHORT_DESCRIPTION_LENGTH = 64

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

ALLOWED_FRONTMATTER_KEYS = {"name", "description"}
ALLOWED_OPENAI_TOP_LEVEL_KEYS = {"interface", "dependencies", "policy"}
ALLOWED_INTERFACE_KEYS = {
    "display_name",
    "short_description",
    "default_prompt",
    "icon_small",
    "icon_large",
    "brand_color",
}
REQUIRED_INTERFACE_KEYS = {"display_name", "short_description"}


def load_skill_frontmatter(skill_md_path):
    try:
        frontmatter = parse_frontmatter_file(skill_md_path)
    except YamlParseError as exc:
        return None, str(exc)

    return frontmatter, None


def validate_frontmatter(frontmatter):
    unexpected_keys = set(frontmatter.keys()) - ALLOWED_FRONTMATTER_KEYS
    if unexpected_keys:
        allowed = ", ".join(sorted(ALLOWED_FRONTMATTER_KEYS))
        unexpected = ", ".join(sorted(unexpected_keys))
        return (
            False,
            f"Unexpected key(s) in SKILL.md frontmatter: {unexpected}. "
            f"Allowed properties are: {allowed}",
        )

    if "name" not in frontmatter:
        return False, "Missing 'name' in frontmatter"
    if "description" not in frontmatter:
        return False, "Missing 'description' in frontmatter"

    name = frontmatter.get("name", "")
    if isinstance(name, NestedValue) or not isinstance(name, str):
        return False, f"Name must be a string, got {type(name).__name__}"
    name = name.strip()
    if not name:
        return False, "Name must not be empty"
    if not re.match(r"^[a-z0-9-]+$", name):
        return (
            False,
            f"Name '{name}' should be hyphen-case "
            "(lowercase letters, digits, and hyphens only)",
        )
    if name.startswith("-") or name.endswith("-") or "--" in name:
        return (
            False,
            f"Name '{name}' cannot start/end with hyphen or contain consecutive hyphens",
        )
    if len(name) > MAX_SKILL_NAME_LENGTH:
        return (
            False,
            f"Name is too long ({len(name)} characters). "
            f"Maximum is {MAX_SKILL_NAME_LENGTH} characters.",
        )

    description = frontmatter.get("description", "")
    if isinstance(description, NestedValue) or not isinstance(description, str):
        return False, f"Description must be a string, got {type(description).__name__}"
    description = description.strip()
    if not description:
        return False, "Description must not be empty"
    if "<" in description or ">" in description:
        return False, "Description cannot contain angle brackets (< or >)"
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return (
            False,
            f"Description is too long ({len(description)} characters). "
            f"Maximum is {MAX_DESCRIPTION_LENGTH} characters.",
        )

    return True, None


def validate_openai_yaml(skill_path, skill_name):
    openai_path = skill_path / "agents" / "openai.yaml"
    if not openai_path.exists():
        return True, None

    try:
        sections, interface = load_openai_sections(openai_path)
    except YamlParseError as exc:
        return False, f"Invalid YAML in agents/openai.yaml: {exc}"

    top_level_keys = [section.key for section in sections]
    unexpected_top_level = set(top_level_keys) - ALLOWED_OPENAI_TOP_LEVEL_KEYS
    if unexpected_top_level:
        allowed = ", ".join(sorted(ALLOWED_OPENAI_TOP_LEVEL_KEYS))
        unexpected = ", ".join(sorted(unexpected_top_level))
        return (
            False,
            f"Unexpected top-level key(s) in agents/openai.yaml: {unexpected}. "
            f"Allowed properties are: {allowed}",
        )

    interface_section = next((section for section in sections if section.key == "interface"), None)
    if interface_section is None:
        return False, "agents/openai.yaml must contain an 'interface' mapping"
    if interface_section.header_value.strip():
        return False, "agents/openai.yaml interface must be a nested mapping"

    unexpected_interface_keys = set(interface.keys()) - ALLOWED_INTERFACE_KEYS
    if unexpected_interface_keys:
        allowed = ", ".join(sorted(ALLOWED_INTERFACE_KEYS))
        unexpected = ", ".join(sorted(unexpected_interface_keys))
        return (
            False,
            f"Unexpected interface key(s) in agents/openai.yaml: {unexpected}. "
            f"Allowed properties are: {allowed}",
        )

    missing_interface_keys = [
        key for key in sorted(REQUIRED_INTERFACE_KEYS) if key not in interface
    ]
    if missing_interface_keys:
        missing = ", ".join(missing_interface_keys)
        return (
            False,
            f"agents/openai.yaml is missing required interface field(s): {missing}",
        )

    display_name = interface.get("display_name")
    if isinstance(display_name, NestedValue) or not isinstance(display_name, str) or not display_name.strip():
        return False, "interface.display_name must be a non-empty string"

    short_description = interface.get("short_description")
    if isinstance(short_description, NestedValue) or not isinstance(short_description, str):
        return False, "interface.short_description must be a string"
    short_description = short_description.strip()
    if not (
        MIN_SHORT_DESCRIPTION_LENGTH
        <= len(short_description)
        <= MAX_SHORT_DESCRIPTION_LENGTH
    ):
        return (
            False,
            "interface.short_description must be "
            f"{MIN_SHORT_DESCRIPTION_LENGTH}-{MAX_SHORT_DESCRIPTION_LENGTH} characters "
            f"(got {len(short_description)})",
        )

    default_prompt = interface.get("default_prompt")
    if default_prompt is not None:
        if (
            isinstance(default_prompt, NestedValue)
            or not isinstance(default_prompt, str)
            or not default_prompt.strip()
        ):
            return False, "interface.default_prompt must be a non-empty string when present"
        skill_token = f"${skill_name}"
        if skill_token not in default_prompt:
            return (
                False,
                f"interface.default_prompt must explicitly mention {skill_token}",
            )

    brand_color = interface.get("brand_color")
    if brand_color is not None:
        if (
            isinstance(brand_color, NestedValue)
            or not isinstance(brand_color, str)
            or not HEX_COLOR_RE.match(brand_color)
        ):
            return False, "interface.brand_color must be a string in #RRGGBB format"

    for icon_key in ("icon_small", "icon_large"):
        icon_path = interface.get(icon_key)
        if icon_path is None:
            continue
        if isinstance(icon_path, NestedValue) or not isinstance(icon_path, str) or not icon_path.strip():
            return False, f"interface.{icon_key} must be a non-empty string when present"

        icon_file = Path(icon_path)
        if icon_file.is_absolute():
            return False, f"interface.{icon_key} must use a relative path"

        resolved_icon = (skill_path / icon_file).resolve()
        if not resolved_icon.exists():
            return (
                False,
                f"interface.{icon_key} points to a missing file: {icon_path}",
            )

    return True, None


def validate_skill(skill_path):
    """Basic validation of a skill."""
    skill_path = Path(skill_path)

    skill_md = skill_path / "SKILL.md"
    if not skill_md.exists():
        return False, "SKILL.md not found"

    frontmatter, error = load_skill_frontmatter(skill_md)
    if error:
        return False, error

    valid, error = validate_frontmatter(frontmatter)
    if not valid:
        return False, error

    valid, error = validate_openai_yaml(skill_path, frontmatter["name"].strip())
    if not valid:
        return False, error

    return True, "Skill is valid!"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python quick_validate.py <skill_directory>")
        sys.exit(1)

    valid, message = validate_skill(sys.argv[1])
    print(message)
    sys.exit(0 if valid else 1)
