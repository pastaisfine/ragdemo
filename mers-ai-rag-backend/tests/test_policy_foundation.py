import json
from pathlib import Path

from conversation.models import Language
from conversation.templates import get_template
from policies import (
    POLICY_REGISTRY,
    PROTOTYPE_BRANCH_SELECTOR,
    PolicyCoverage,
    PolicyCursor,
    next_policy_template,
    normalize_first_emergency_text,
    select_fire_branch,
    select_road_branch,
)


BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _walk(cursor: PolicyCursor, **kwargs: object) -> list[str]:
    emitted: list[str] = []
    while True:
        turn = next_policy_template(cursor, **kwargs)  # type: ignore[arg-type]
        if turn.template_id is None:
            break
        emitted.append(turn.template_id)
        if turn.terminal:
            break
        cursor = turn.cursor
    return emitted


def test_all_23_retrievable_sops_are_detailed_with_steps():
    retrieval_config = json.loads(
        (BACKEND_ROOT / "data" / "retrieval_signals.json").read_text(encoding="utf-8")
    )
    retrievable_ids = set(retrieval_config["sops"])
    detailed = {
        sop_id
        for sop_id, policy in POLICY_REGISTRY.items()
        if policy.coverage == PolicyCoverage.DETAILED
    }

    assert len(retrievable_ids) == 23
    assert set(POLICY_REGISTRY) == retrievable_ids
    assert all(policy.agencies for policy in POLICY_REGISTRY.values())
    assert detailed == set(POLICY_REGISTRY)
    assert len(detailed) == 23
    assert all(policy.steps for policy in POLICY_REGISTRY.values())


def test_cardiac_policy_steps_in_order_through_compressions_started():
    policy = POLICY_REGISTRY["MED-CARDIAC-ARREST-001"]
    assert [step.step_id for step in policy.steps] == [
        "check_response",
        "check_breathing",
        "use_speakerphone",
        "place_flat",
        "position_hands",
        "start_compressions",
        "compressions_started",
    ]


def test_fire_and_road_policy_branch_order():
    fire = POLICY_REGISTRY["FIR-001-BUILDING-FIRE"]
    road = POLICY_REGISTRY["TRA-001-ROAD-TRAFFIC-COLLISION"]

    assert [branch.branch_id for branch in fire.branches] == [
        "evacuate",
        "smoke",
        "trapped",
    ]
    assert [branch.branch_id for branch in road.branches] == [
        "traffic",
        "fuel",
        "casualty_movement",
    ]


def test_policy_steps_have_english_templates_and_no_secondary_transition():
    for policy in POLICY_REGISTRY.values():
        assert policy.allows_secondary_policy_transition is False
        for step in policy.steps:
            assert get_template(step.template_id, Language.ENGLISH)


def test_prototype_branch_selectors_normalize_text_and_apply_priority():
    assert PROTOTYPE_BRANCH_SELECTOR == "simple_normalized_keyword_match"
    assert normalize_first_emergency_text("  SMOKE -- PERSON TRAPPED! ") == (
        "smoke person trapped"
    )
    assert select_fire_branch("There is SMOKE, and we are trapped!") == "trapped"
    assert select_fire_branch("Asap is filling the stairs") == "smoke"
    assert select_fire_branch("The kitchen is on fire") == "evacuate"
    assert select_road_branch("Traffic surrounds a DIESEL fuel leak") == "fuel"
    assert select_road_branch("Cars are moving in traffic") == "traffic"
    assert select_road_branch("A passenger is hurt") == "casualty_movement"


def test_cardiac_cursor_requires_compressions_started_confirmation_for_terminal():
    cursor = PolicyCursor(sop_id="MED-CARDIAC-ARREST-001")
    emitted = []

    for _ in POLICY_REGISTRY[cursor.sop_id].steps:
        turn = next_policy_template(cursor)
        emitted.append(turn.template_id)
        assert turn.terminal is False
        cursor = turn.cursor

    waiting = next_policy_template(cursor)
    assert emitted[-2:] == [
        "cardiac.start_compressions",
        "cardiac.compressions_started",
    ]
    assert waiting.template_id == "cardiac.compressions_started"
    assert waiting.terminal is False

    terminal = next_policy_template(
        waiting.cursor, compressions_started_confirmed=True
    )
    assert terminal.template_id == "terminal.simulated_agency_assignment"
    assert terminal.terminal is True


def test_fire_and_road_cursors_walk_full_branch_before_terminal():
    cases = (
        (
            "FIR-001-BUILDING-FIRE",
            "Smoke everywhere and two people are TRAPPED",
            "trapped",
            ["fire.trapped", "fire.smoke"],
        ),
        (
            "TRA-001-ROAD-TRAFFIC-COLLISION",
            "Traffic is moving beside a petrol leak",
            "fuel",
            ["road.fuel", "road.traffic", "road.casualty_movement"],
        ),
    )

    for sop_id, text, branch_id, expected_steps in cases:
        emitted = _walk(
            PolicyCursor(sop_id=sop_id), first_emergency_text=text
        )
        assert emitted[-(len(expected_steps) + 1) : -1] == expected_steps
        assert emitted[-1] == "terminal.simulated_agency_assignment"
        first_turn = next_policy_template(
            PolicyCursor(sop_id=sop_id), first_emergency_text=text
        )
        assert first_turn.cursor.selected_branch == branch_id


def test_universal_only_policy_cursor_walks_steps_then_terminal():
    emitted = _walk(PolicyCursor(sop_id="MED-003-CHEST-PAIN"))
    assert emitted[0] == "med003.step1"
    assert emitted[-1] == "terminal.simulated_agency_assignment"


def test_choking_cursor_includes_critical_age_question():
    emitted = _walk(PolicyCursor(sop_id="MED-005-CHOKING"))
    assert "med005.question_age" in emitted
    assert emitted[-1] == "terminal.simulated_agency_assignment"
