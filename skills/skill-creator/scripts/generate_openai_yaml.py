#!/usr/bin/env python3
"""
OpenAI YAML Generator - Creates agents/openai.yaml for a skill folder.

Usage:
    generate_openai_yaml.py <skill_dir> [--name <skill_name>] [--interface key=value]
"""

import argparse
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from skill_yaml import NestedValue, YamlParseError, dump_yaml_string, load_frontmatter, load_openai_sections

ACRONYMS = {
    "GH",
    "MCP",
    "API",
    "CI",
    "CLI",
    "LLM",
    "PDF",
    "PR",
    "UI",
    "URL",
    "SQL",
}

BRANDS = {
    "openai": "OpenAI",
    "openapi": "OpenAPI",
    "github": "GitHub",
    "pagerduty": "PagerDuty",
    "datadog": "DataDog",
    "sqlite": "SQLite",
    "fastapi": "FastAPI",
}

SMALL_WORDS = {"and", "or", "to", "up", "with"}

ALLOWED_INTERFACE_KEYS = {
    "display_name",
    "short_description",
    "icon_small",
    "icon_large",
    "brand_color",
    "default_prompt",
}

MIN_SHORT_DESCRIPTION_LENGTH = 25
MAX_SHORT_DESCRIPTION_LENGTH = 64


def format_display_name(skill_name):
    words = [word for word in skill_name.split("-") if word]
    formatted = []
    for index, word in enumerate(words):
        lower = word.lower()
        upper = word.upper()
        if upper in ACRONYMS:
            formatted.append(upper)
            continue
        if lower in BRANDS:
            formatted.append(BRANDS[lower])
            continue
        if index > 0 and lower in SMALL_WORDS:
            formatted.append(lower)
            continue
        formatted.append(word.capitalize())
    return " ".join(formatted)


def generate_short_description(display_name):
    description = f"Help with {display_name} tasks"

    if len(description) < MIN_SHORT_DESCRIPTION_LENGTH:
        description = f"Help with {display_name} tasks and workflows"
    if len(description) < MIN_SHORT_DESCRIPTION_LENGTH:
        description = f"Help with {display_name} tasks with guidance"

    if len(description) > MAX_SHORT_DESCRIPTION_LENGTH:
        description = f"Help with {display_name}"
    if len(description) > MAX_SHORT_DESCRIPTION_LENGTH:
        description = f"{display_name} helper"
    if len(description) > MAX_SHORT_DESCRIPTION_LENGTH:
        description = f"{display_name} tools"
    if len(description) > MAX_SHORT_DESCRIPTION_LENGTH:
        suffix = " helper"
        max_name_length = MAX_SHORT_DESCRIPTION_LENGTH - len(suffix)
        trimmed = display_name[:max_name_length].rstrip()
        description = f"{trimmed}{suffix}"
    if len(description) > MAX_SHORT_DESCRIPTION_LENGTH:
        description = description[:MAX_SHORT_DESCRIPTION_LENGTH].rstrip()

    if len(description) < MIN_SHORT_DESCRIPTION_LENGTH:
        description = f"{description} workflows"
        if len(description) > MAX_SHORT_DESCRIPTION_LENGTH:
            description = description[:MAX_SHORT_DESCRIPTION_LENGTH].rstrip()

    return description


def generate_default_prompt(skill_name):
    skill_topic = skill_name.replace("-", " ")
    return f"Use ${skill_name} to help with {skill_topic} tasks."


def read_frontmatter_name(skill_dir):
    skill_md = Path(skill_dir) / "SKILL.md"
    if not skill_md.exists():
        print(f"[ERROR] SKILL.md not found in {skill_dir}")
        return None
    try:
        frontmatter = load_frontmatter(skill_md)
    except YamlParseError as exc:
        print(f"[ERROR] {exc}")
        return None
    name = frontmatter.get("name", "")
    if isinstance(name, NestedValue) or not isinstance(name, str) or not name.strip():
        print("[ERROR] Frontmatter 'name' is missing or invalid.")
        return None
    return name.strip()


def parse_interface_overrides(raw_overrides):
    overrides = {}
    optional_order = []
    for item in raw_overrides:
        if "=" not in item:
            print(f"[ERROR] Invalid interface override '{item}'. Use key=value.")
            return None, None
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            print(f"[ERROR] Invalid interface override '{item}'. Key is empty.")
            return None, None
        if key not in ALLOWED_INTERFACE_KEYS:
            allowed = ", ".join(sorted(ALLOWED_INTERFACE_KEYS))
            print(f"[ERROR] Unknown interface field '{key}'. Allowed: {allowed}")
            return None, None
        overrides[key] = value
        if key not in ("display_name", "short_description", "default_prompt") and key not in optional_order:
            optional_order.append(key)
    return overrides, optional_order


def validate_interface_values(skill_name, display_name, short_description, default_prompt):
    if not display_name.strip():
        print("[ERROR] display_name must not be empty.")
        return False

    if not (MIN_SHORT_DESCRIPTION_LENGTH <= len(short_description) <= MAX_SHORT_DESCRIPTION_LENGTH):
        print(
            "[ERROR] short_description must be "
            f"{MIN_SHORT_DESCRIPTION_LENGTH}-{MAX_SHORT_DESCRIPTION_LENGTH} characters "
            f"(got {len(short_description)})."
        )
        return False

    if not default_prompt.strip():
        print("[ERROR] default_prompt must not be empty.")
        return False

    skill_token = f"${skill_name}"
    if skill_token not in default_prompt:
        print(f"[ERROR] default_prompt must explicitly mention {skill_token}.")
        return False

    return True


def read_existing_openai_yaml(skill_dir):
    openai_path = Path(skill_dir) / "agents" / "openai.yaml"
    if not openai_path.exists():
        return [], {}

    try:
        sections, interface = load_openai_sections(openai_path)
    except YamlParseError as exc:
        print(f"[ERROR] Invalid YAML in {openai_path}: {exc}")
        return None, None

    return sections, interface


def build_optional_key_order(existing_interface, override_order):
    ordered = []
    for key in ("icon_small", "icon_large", "brand_color"):
        if key in existing_interface and key not in ordered:
            ordered.append(key)
    for key in override_order:
        if key not in ordered:
            ordered.append(key)
    return ordered


def write_openai_yaml(skill_dir, skill_name, raw_overrides):
    overrides, optional_order = parse_interface_overrides(raw_overrides)
    if overrides is None:
        return None

    existing_sections, existing_interface = read_existing_openai_yaml(skill_dir)
    if existing_sections is None:
        return None

    existing_interface = existing_interface or {}

    display_name = (
        overrides.get("display_name")
        or existing_interface.get("display_name")
        or format_display_name(skill_name)
    )
    short_description = (
        overrides.get("short_description")
        or existing_interface.get("short_description")
        or generate_short_description(display_name)
    )
    default_prompt = (
        overrides.get("default_prompt")
        or existing_interface.get("default_prompt")
        or generate_default_prompt(skill_name)
    )

    if not validate_interface_values(
        skill_name, display_name, short_description, default_prompt
    ):
        return None

    interface_lines = [
        "interface:",
        f"  display_name: {dump_yaml_string(display_name)}",
        f"  short_description: {dump_yaml_string(short_description)}",
        f"  default_prompt: {dump_yaml_string(default_prompt)}",
    ]

    for key in build_optional_key_order(existing_interface, optional_order):
        value = overrides.get(key, existing_interface.get(key))
        if value is not None:
            if isinstance(value, NestedValue):
                print(f"[ERROR] interface.{key} must be a plain string value.")
                return None
            interface_lines.append(f"  {key}: {dump_yaml_string(str(value))}")

    agents_dir = Path(skill_dir) / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    output_path = agents_dir / "openai.yaml"
    interface_text = "\n".join(interface_lines)

    rendered_sections = []
    replaced_interface = False
    for section in existing_sections:
        if section.key == "interface":
            rendered_sections.append(interface_text)
            replaced_interface = True
        else:
            rendered_sections.append(section.render())
    if not replaced_interface:
        rendered_sections.insert(0, interface_text)

    output_path.write_text("\n\n".join(rendered_sections).rstrip() + "\n", encoding="utf-8")
    print(f"[OK] Wrote agents/openai.yaml")
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description="Create agents/openai.yaml for a skill directory.",
    )
    parser.add_argument("skill_dir", help="Path to the skill directory")
    parser.add_argument(
        "--name",
        help="Skill name override (defaults to SKILL.md frontmatter)",
    )
    parser.add_argument(
        "--interface",
        action="append",
        default=[],
        help="Interface override in key=value format (repeatable)",
    )
    args = parser.parse_args()

    skill_dir = Path(args.skill_dir).resolve()
    if not skill_dir.exists():
        print(f"[ERROR] Skill directory not found: {skill_dir}")
        sys.exit(1)
    if not skill_dir.is_dir():
        print(f"[ERROR] Path is not a directory: {skill_dir}")
        sys.exit(1)

    skill_name = args.name or read_frontmatter_name(skill_dir)
    if not skill_name:
        sys.exit(1)

    result = write_openai_yaml(skill_dir, skill_name, args.interface)
    if result:
        sys.exit(0)
    sys.exit(1)


if __name__ == "__main__":
    main()
