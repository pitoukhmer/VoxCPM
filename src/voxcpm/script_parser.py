"""Parse screenplay-style multi-character scripts.

Supported formats
─────────────────
Standard:
  # Scene 1: Title           ← scene break (long pause)
  [Character] dialogue       ← tagged dialogue line
  Untagged line              ← treated as Narrator
  (blank line)               ← natural pause

Timestamped (auto-detected):
  [HH:MM:SS] [Character] dialogue
  [HH:MM:SS] [Character] One... [HH:MM:SS] two...   ← inline timestamps stripped
  [HH:MM:SS] [END]                                   ← ignored
  # Scene 1: Title                                   ← still valid inside timestamped scripts
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional

# Standard character line: [CharName] text
_CHAR_RE = re.compile(r"^\[([^\]]+)\]\s+(.+)$")
# Scene break
_SCENE_RE = re.compile(r"^#\s*(.*)$")
# Timestamp prefix at the very start: [HH:MM:SS]
_TS_PREFIX_RE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\]\s*")
# Inline timestamps anywhere in text: [HH:MM:SS]
_INLINE_TS_RE = re.compile(r"\[\d{2}:\d{2}:\d{2}\]\s*")

THEMES = ["default", "drama", "action", "commercial", "children"]

_GAPS = {
    "default":    {"same": 0.3, "diff": 0.5, "blank": 0.8,  "scene": 1.2},
    "drama":      {"same": 0.5, "diff": 0.7, "blank": 1.2,  "scene": 2.0},
    "action":     {"same": 0.15,"diff": 0.25,"blank": 0.5,  "scene": 0.8},
    "commercial": {"same": 0.2, "diff": 0.3, "blank": 0.5,  "scene": 0.6},
    "children":   {"same": 0.4, "diff": 0.6, "blank": 1.0,  "scene": 1.5},
}


def _ts_to_sec(ts: str) -> float:
    """'HH:MM:SS' → total seconds."""
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


@dataclass
class ScriptLine:
    character: str
    text: str
    gap_after: float
    line_number: int
    timestamp_sec: Optional[float] = field(default=None)  # set when script has timestamps


def parse_script(text: str, theme: str = "default") -> List[ScriptLine]:
    """Parse script text into structured dialogue lines.

    Automatically detects whether the script uses timestamp prefixes and
    strips them + inline timestamps from the dialogue text.
    """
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

        # Strip leading timestamp (e.g. [00:01:23])
        ts_sec: Optional[float] = None
        ts_match = _TS_PREFIX_RE.match(stripped)
        if ts_match:
            ts_sec = _ts_to_sec(ts_match.group(1))
            stripped = stripped[ts_match.end():]   # remove the timestamp prefix

        # Skip terminal markers like [END], [FIN], bare END
        if re.match(r"^\[?(END|FIN|THE END)\]?\.?$", stripped, re.IGNORECASE):
            continue

        # Parse [CharName] text
        m = _CHAR_RE.match(stripped)
        if m:
            char = m.group(1).strip()
            text_part = m.group(2).strip()
            # Also skip if char itself is a terminal marker (e.g. [END] with no text won't reach here,
            # but guard against edge cases)
            if char.upper() in ("END", "FIN", "THE END"):
                continue
        else:
            char = "Narrator"
            text_part = stripped

        # Strip any remaining inline timestamps from the dialogue text
        text_part = _INLINE_TS_RE.sub("", text_part).strip()
        if not text_part:
            continue

        gap = gaps["same"] if char == prev_char else gaps["diff"]
        result.append(ScriptLine(
            character=char,
            text=text_part,
            gap_after=gap,
            line_number=i + 1,
            timestamp_sec=ts_sec,
        ))
        prev_char = char

    # Last line gets no trailing gap
    if result:
        result[-1].gap_after = 0.0

    # If the script has timestamps, recompute gap_after from timestamp differences
    # gap_after[i] = ts[i+1] - ts[i]  (total time budget for this line incl. speech)
    # We use it as-is here; the assembler uses actual audio duration + gap separately.
    ts_lines = [ln for ln in result if ln.timestamp_sec is not None]
    if len(ts_lines) >= 2:
        for j in range(len(ts_lines) - 1):
            diff = ts_lines[j + 1].timestamp_sec - ts_lines[j].timestamp_sec
            # Only override if diff is a plausible gap (0.1s – 30s)
            if 0.1 <= diff <= 30.0:
                ts_lines[j].gap_after = round(diff, 2)
        ts_lines[-1].gap_after = 0.0

    return result


def is_timestamped(lines: List[ScriptLine]) -> bool:
    """True if at least half the lines carry a timestamp."""
    ts_count = sum(1 for ln in lines if ln.timestamp_sec is not None)
    return len(lines) > 0 and ts_count >= len(lines) // 2


def get_characters(lines: List[ScriptLine]) -> List[str]:
    seen, chars = set(), []
    for ln in lines:
        if ln.character not in seen:
            seen.add(ln.character)
            chars.append(ln.character)
    return chars
