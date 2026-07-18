import re
import unicodedata


PROTOTYPE_BRANCH_SELECTOR = "simple_normalized_keyword_match"

_FIRE_SIGNALS = (
    ("trapped", ("trapped", "cannot get out", "cant get out", "terperangkap")),
    ("smoke", ("smoke", "smoky", "asap")),
)
_ROAD_SIGNALS = (
    ("fuel", ("fuel", "petrol", "diesel", "gasoline", "bahan api")),
    ("traffic", ("traffic", "roadway", "lane", "trafik", "jalan raya")),
)


def normalize_first_emergency_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


def _select(text: str, signals: tuple[tuple[str, tuple[str, ...]], ...], default: str) -> str:
    normalized = normalize_first_emergency_text(text)
    padded = f" {normalized} "
    for branch, phrases in signals:
        if any(f" {phrase} " in padded for phrase in phrases):
            return branch
    return default


def select_fire_branch(first_emergency_text: str) -> str:
    """Select a fire branch using simple prototype keyword priority."""
    return _select(first_emergency_text, _FIRE_SIGNALS, "evacuate")


def select_road_branch(first_emergency_text: str) -> str:
    """Select a road branch using simple prototype keyword priority."""
    return _select(first_emergency_text, _ROAD_SIGNALS, "casualty_movement")
