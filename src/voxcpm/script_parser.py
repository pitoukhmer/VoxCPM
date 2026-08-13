"""Parse screenplay-style multi-character scripts.

Format:
  # Scene 1: Title        <- scene break (long pause)
  [Character] dialogue    <- tagged dialogue line
  Untagged line           <- treated as Narrator
  (blank line)            <- natural pause

Themes control gap timing between lines.
"""
import re
from dataclasses import dataclass
from typing import List, Optional

_CHAR_RE = re.compile(r"^\[([^\]]+)\]\s+(.+)$")
_SCENE_RE = re.compile(r"^#\s*(.*)$")

THEMES = ["default", "drama", "action", "commercial", "children"]

_GAPS = {
    "default":    {"same": 0.3, "diff": 0.5, "blank": 0.8,  "scene": 1.2},
    "drama":      {"same": 0.5, "diff": 0.7, "blank": 1.2,  "scene": 2.0},
    "action":     {"same": 0.15,"diff": 0.25,"blank": 0.5,  "scene": 0.8},
    "commercial": {"same": 0.2, "diff": 0.3, "blank": 0.5,  "scene": 0.6},
    "children":   {"same": 0.4, "diff": 0.6, "blank": 1.0,  "scene": 1.5},
}


@dataclass
class ScriptLine:
    character: str
    text: str
    gap_after: float
    line_number: int


def parse_script(text: str, theme: str = "default") -> List[ScriptLine]:
    """Parse script text into structured dialogue lines."""
    gaps = _GAPS.get(theme, _GAPS["default"])
    raw_lines = text.splitlines()
    result: List[ScriptLine] = []
    prev_char: Optional[str] = None

    for i, raw in enumerate(raw_lines):
        stripped = raw.strip()

        if not stripped:
            if result:
                result[-1].gap_after = max(result[-1].gap_after, gaps["blank"])
            continue

        if _SCENE_RE.match(stripped):
            if result:
                result[-1].gap_after = gaps["scene"]
            prev_char = None
            continue

        m = _CHAR_RE.match(stripped)
        if m:
            char, text_part = m.group(1).strip(), m.group(2).strip()
        else:
            char, text_part = "Narrator", stripped

        gap = gaps["same"] if char == prev_char else gaps["diff"]
        result.append(ScriptLine(character=char, text=text_part, gap_after=gap, line_number=i + 1))
        prev_char = char

    if result:
        result[-1].gap_after = 0.0

    return result


def get_characters(lines: List[ScriptLine]) -> List[str]:
    seen, chars = set(), []
    for ln in lines:
        if ln.character not in seen:
            seen.add(ln.character)
            chars.append(ln.character)
    return chars
