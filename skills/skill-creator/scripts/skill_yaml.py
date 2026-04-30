#!/usr/bin/env python3
"""
Minimal YAML helpers for skill-creator scripts.

These utilities support the small YAML subset used by SKILL.md frontmatter and
agents/openai.yaml so the scripts can run on a stock Python install without
PyYAML.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---(?:\r?\n|$)", re.DOTALL)
KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
INTEGER_RE = re.compile(r"^[+-]?\d+$")
FLOAT_RE = re.compile(r"^[+-]?\d+\.\d+$")
BLOCK_SCALAR_RE = re.compile(r"^[|>][+-]?$")


class YamlParseError(ValueError):
    """Raised when a supported YAML subset cannot be parsed."""


@dataclass(frozen=True)
class NestedValue:
    """Placeholder for nested or collection values that are not plain scalars."""

    raw_text: str


@dataclass(frozen=True)
class YamlSection:
    key: str
    header_value: str
    child_lines: tuple[str, ...]
    raw_lines: tuple[str, ...]

    def render(self) -> str:
        return "\n".join(self.raw_lines).rstrip("\n")


def dump_yaml_string(value: str) -> str:
    """Render a YAML-safe double-quoted string."""
    return json.dumps(value, ensure_ascii=False)


def _parse_scalar(raw_value: str):
    value = raw_value.strip()
    if not value:
        return ""

    if value.startswith('"') and value.endswith('"'):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise YamlParseError(f"Invalid double-quoted string: {exc}") from exc

    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")

    if (value.startswith("[") and value.endswith("]")) or (
        value.startswith("{") and value.endswith("}")
    ):
        return NestedValue(value)

    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in {"null", "~"}:
        return None
    if INTEGER_RE.match(value):
        return int(value)
    if FLOAT_RE.match(value):
        return float(value)

    return value


def _normalize_block_lines(lines: Sequence[str]) -> List[str]:
    content_lines = [line for line in lines if line.strip()]
    if not content_lines:
        return ["" for _ in lines]

    min_indent = min(len(line) - len(line.lstrip(" ")) for line in content_lines)
    normalized: List[str] = []
    for line in lines:
        if not line.strip():
            normalized.append("")
        else:
            normalized.append(line[min_indent:])
    return normalized


def _fold_block_lines(lines: Sequence[str]) -> str:
    paragraphs: List[str] = []
    current: List[str] = []

    for line in lines:
        if not line.strip():
            if current:
                paragraphs.append(" ".join(part.strip() for part in current).strip())
                current = []
            paragraphs.append("")
            continue
        current.append(line)

    if current:
        paragraphs.append(" ".join(part.strip() for part in current).strip())

    while paragraphs and not paragraphs[-1]:
        paragraphs.pop()

    return "\n".join(paragraphs)


def _parse_block_scalar(header_value: str, child_lines: Sequence[str]):
    marker = header_value.strip()
    if not BLOCK_SCALAR_RE.match(marker):
        return None

    normalized_lines = _normalize_block_lines(child_lines)
    if marker.startswith(">"):
        return _fold_block_lines(normalized_lines)
    return "\n".join(normalized_lines).rstrip("\n")


def _split_mapping_sections_from_lines(lines: Sequence[str], base_indent: int) -> List[YamlSection]:
    sections: List[YamlSection] = []
    current: Optional[Dict[str, object]] = None

    for line_number, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped:
            if current is not None:
                current["raw_lines"].append(line)
                current["child_lines"].append(line)
            continue

        if line.lstrip().startswith("#"):
            if current is not None:
                current["raw_lines"].append(line)
                current["child_lines"].append(line)
            continue

        leading_spaces = len(line) - len(line.lstrip(" "))
        if leading_spaces < base_indent:
            raise YamlParseError(
                f"Unexpected indentation at line {line_number}: {line!r}"
            )

        if leading_spaces == base_indent:
            if current is not None:
                sections.append(
                    YamlSection(
                        key=current["key"],
                        header_value=current["header_value"],
                        child_lines=tuple(current["child_lines"]),
                        raw_lines=tuple(current["raw_lines"]),
                    )
                )

            stripped_line = line[base_indent:]
            if ":" not in stripped_line:
                raise YamlParseError(
                    f"Expected a mapping entry at line {line_number}: {line!r}"
                )

            key, header_value = stripped_line.split(":", 1)
            key = key.strip()
            if not KEY_RE.match(key):
                raise YamlParseError(f"Invalid key {key!r} at line {line_number}")

            current = {
                "key": key,
                "header_value": header_value.lstrip(" "),
                "child_lines": [],
                "raw_lines": [line],
            }
            continue

        if current is None:
            raise YamlParseError(
                f"Unexpected nested content before any key at line {line_number}: {line!r}"
            )

        current["raw_lines"].append(line)
        current["child_lines"].append(line)

    if current is not None:
        sections.append(
            YamlSection(
                key=current["key"],
                header_value=current["header_value"],
                child_lines=tuple(current["child_lines"]),
                raw_lines=tuple(current["raw_lines"]),
            )
        )

    return sections


def split_mapping_sections(text: str, base_indent: int = 0) -> List[YamlSection]:
    return _split_mapping_sections_from_lines(text.splitlines(), base_indent)


def parse_mapping_lines(lines: Sequence[str], base_indent: int) -> Dict[str, object]:
    sections = _split_mapping_sections_from_lines(list(lines), base_indent)
    mapping: Dict[str, object] = {}

    for section in sections:
        block_scalar = _parse_block_scalar(section.header_value, section.child_lines)
        if block_scalar is not None:
            mapping[section.key] = block_scalar
            continue

        has_nested_content = any(
            child_line.strip() and not child_line.lstrip().startswith("#")
            for child_line in section.child_lines
        )
        if has_nested_content:
            if section.header_value.strip():
                raise YamlParseError(
                    f"Key {section.key!r} cannot mix an inline value and a nested block"
                )
            mapping[section.key] = NestedValue("\n".join(section.child_lines).rstrip())
            continue
        mapping[section.key] = _parse_scalar(section.header_value)

    return mapping


def extract_frontmatter(content: str) -> str:
    if not content.startswith("---"):
        raise YamlParseError("No YAML frontmatter found")

    match = FRONTMATTER_RE.match(content)
    if not match:
        raise YamlParseError("Invalid frontmatter format")

    return match.group(1)


def load_frontmatter(skill_md_path) -> Dict[str, object]:
    content = Path(skill_md_path).read_text(encoding="utf-8-sig")
    frontmatter_text = extract_frontmatter(content)
    return parse_mapping_lines(frontmatter_text.splitlines(), 0)


def load_openai_sections(openai_path) -> Tuple[List[YamlSection], Dict[str, object]]:
    content = Path(openai_path).read_text(encoding="utf-8-sig")
    sections = split_mapping_sections(content, 0)
    interface_section = next((section for section in sections if section.key == "interface"), None)
    interface: Dict[str, object] = {}
    if interface_section is not None:
        interface = parse_mapping_lines(interface_section.child_lines, 2)
    return sections, interface
