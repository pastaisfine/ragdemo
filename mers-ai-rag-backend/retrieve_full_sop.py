from pathlib import Path
from functools import lru_cache
import re


FULL_SOP_DIR = Path(__file__).parent / "data" / "full_sops"
COMPACT_SECTION_NAMES = (
    "dispatcher objective",
    "critical questions",
    "caller response script",
    "instruction for untrained caller",
    "if an aed is available",
    "if caller is exhausted",
    "responder guidance",
    "do not",
    "escalate",
)


@lru_cache(maxsize=128)
def load_full_sop(full_sop_ref: str) -> str:
    """
    Load the full SOP markdown file linked from a retrieved skill card.

    Example:
    full_sop_ref = "MED-CARDIAC-ARREST-001.md"
    """
    if not full_sop_ref:
        raise ValueError("Missing full_sop_ref in retrieved skill card metadata.")

    sop_path = (FULL_SOP_DIR / full_sop_ref).resolve()
    sop_root = FULL_SOP_DIR.resolve()

    if sop_root not in sop_path.parents:
        raise ValueError("Full SOP reference must remain inside the SOP directory.")

    if not sop_path.exists():
        raise FileNotFoundError(f"Full SOP file not found: {sop_path}")

    return sop_path.read_text(encoding="utf-8")


def build_compact_sop_context(full_sop: str, max_chars: int = 8000) -> str:
    """Keep operational SOP sections while omitting retrieval and background prose."""
    sections = re.split(r"(?=^#{2,3}\s+)", full_sop, flags=re.MULTILINE)
    selected = []

    for section in sections:
        heading_match = re.match(r"^#{2,3}\s+(.+)$", section, flags=re.MULTILINE)
        if not heading_match:
            continue
        heading = heading_match.group(1).strip().lower()
        if any(name in heading for name in COMPACT_SECTION_NAMES):
            selected.append(section.strip())

    compact = "\n\n".join(selected)
    if not compact:
        compact = full_sop

    return compact[:max_chars]
