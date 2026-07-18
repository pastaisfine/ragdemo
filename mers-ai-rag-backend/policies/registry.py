from types import MappingProxyType
from typing import Mapping

from policies.models import (
    Agency,
    IncidentPolicy,
    PolicyBranch,
    PolicyCoverage,
    PolicyStep,
)


def _step(step_id: str, template_id: str) -> PolicyStep:
    return PolicyStep(step_id=step_id, template_id=template_id)


_CARDIAC_STEPS = (
    _step("check_response", "cardiac.check_response"),
    _step("check_breathing", "cardiac.check_breathing"),
    _step("use_speakerphone", "cardiac.use_speakerphone"),
    _step("place_flat", "cardiac.place_flat"),
    _step("position_hands", "cardiac.position_hands"),
    _step("start_compressions", "cardiac.start_compressions"),
    _step("compressions_started", "cardiac.compressions_started"),
)

# Each fire branch carries its full step sequence (B1): the selected
# branch step first, then the shared safety step.
_FIRE_BRANCHES = {
    "evacuate": (
        _step("evacuate", "fire.evacuate"),
        _step("smoke", "fire.smoke"),
    ),
    "smoke": (
        _step("smoke", "fire.smoke"),
        _step("evacuate", "fire.evacuate"),
    ),
    "trapped": (
        _step("trapped", "fire.trapped"),
        _step("smoke", "fire.smoke"),
    ),
}

# Each road branch carries its full step sequence (B1).
_ROAD_BRANCHES = {
    "traffic": (
        _step("traffic", "road.traffic"),
        _step("fuel", "road.fuel"),
        _step("casualty_movement", "road.casualty_movement"),
    ),
    "fuel": (
        _step("fuel", "road.fuel"),
        _step("traffic", "road.traffic"),
        _step("casualty_movement", "road.casualty_movement"),
    ),
    "casualty_movement": (
        _step("casualty_movement", "road.casualty_movement"),
        _step("traffic", "road.traffic"),
        _step("fuel", "road.fuel"),
    ),
}

_MED002_STEPS = (
    _step("step1", "med002.step1"),
    _step("step2", "med002.step2"),
    _step("step3", "med002.step3"),
)

_MED003_STEPS = (
    _step("step1", "med003.step1"),
    _step("step2", "med003.step2"),
    _step("step3", "med003.step3"),
)

_MED004_STEPS = (
    _step("step1", "med004.step1"),
    _step("step2", "med004.step2"),
    _step("step3", "med004.step3"),
)

_MED005_STEPS = (
    _step("step1", "med005.step1"),
    _step("question_age", "med005.question_age"),
    _step("step2", "med005.step2"),
    _step("step3", "med005.step3"),
    _step("step4", "med005.step4"),
)

_MED006_STEPS = (
    _step("step1", "med006.step1"),
    _step("question_severity", "med006.question_severity"),
    _step("step2", "med006.step2"),
    _step("step3", "med006.step3"),
)

_MED007_STEPS = (
    _step("step1", "med007.step1"),
    _step("step2", "med007.step2"),
    _step("step3", "med007.step3"),
)

_MED008_STEPS = (
    _step("step1", "med008.step1"),
    _step("step2", "med008.step2"),
    _step("step3", "med008.step3"),
)

_MED009_STEPS = (
    _step("step1", "med009.step1"),
    _step("step2", "med009.step2"),
    _step("step3", "med009.step3"),
)

_MED010_STEPS = (
    _step("step1", "med010.step1"),
    _step("step2", "med010.step2"),
    _step("step3", "med010.step3"),
)

_MED011_STEPS = (
    _step("step1", "med011.step1"),
    _step("question_severity", "med011.question_severity"),
    _step("step2", "med011.step2"),
    _step("step3", "med011.step3"),
)

_TRA002_STEPS = (
    _step("step1", "tra002.step1"),
    _step("step2", "tra002.step2"),
    _step("step3", "tra002.step3"),
)

_FIR002_STEPS = (
    _step("step1", "fir002.step1"),
    _step("step2", "fir002.step2"),
    _step("step3", "fir002.step3"),
)

_FIR003_STEPS = (
    _step("step1", "fir003.step1"),
    _step("step2", "fir003.step2"),
    _step("step3", "fir003.step3"),
)

_POL001_STEPS = (
    _step("step1", "pol001.step1"),
    _step("step2", "pol001.step2"),
    _step("step3", "pol001.step3"),
)

_POL002_STEPS = (
    _step("step1", "pol002.step1"),
    _step("step2", "pol002.step2"),
    _step("step3", "pol002.step3"),
)

_POL003_STEPS = (
    _step("step1", "pol003.step1"),
    _step("step2", "pol003.step2"),
    _step("step3", "pol003.step3"),
)

_RES001_STEPS = (
    _step("step1", "res001.step1"),
    _step("step2", "res001.step2"),
    _step("step3", "res001.step3"),
)

_DIS001_STEPS = (
    _step("step1", "dis001.step1"),
    _step("step2", "dis001.step2"),
    _step("step3", "dis001.step3"),
)

_MCI001_STEPS = (
    _step("step1", "mci001.step1"),
    _step("step2", "mci001.step2"),
    _step("step3", "mci001.step3"),
)

_MH001_STEPS = (
    _step("step1", "mh001.step1"),
    _step("step2", "mh001.step2"),
    _step("step3", "mh001.step3"),
)

_AGENCIES_BY_SOP: dict[str, tuple[Agency, ...]] = {
    "MED-CARDIAC-ARREST-001": (Agency.AMBULANCE,),
    "MED-002-BREATHING-DIFFICULTY": (Agency.AMBULANCE,),
    "MED-003-CHEST-PAIN": (Agency.AMBULANCE,),
    "MED-004-STROKE": (Agency.AMBULANCE,),
    "MED-005-CHOKING": (Agency.AMBULANCE,),
    "MED-006-SEVERE-BLEEDING": (Agency.AMBULANCE,),
    "MED-007-SEIZURE": (Agency.AMBULANCE,),
    "MED-008-POISONING-OVERDOSE": (Agency.AMBULANCE,),
    "MED-009-BURNS-SCALDS": (Agency.AMBULANCE, Agency.FIRE_AND_RESCUE),
    "MED-010-CHILDBIRTH": (Agency.AMBULANCE,),
    "MED-011-DROWNING": (Agency.AMBULANCE, Agency.FIRE_AND_RESCUE),
    "TRA-001-ROAD-TRAFFIC-COLLISION": (
        Agency.AMBULANCE,
        Agency.POLICE,
        Agency.FIRE_AND_RESCUE,
    ),
    "TRA-002-FALL-HEAD-INJURY": (Agency.AMBULANCE,),
    "FIR-001-BUILDING-FIRE": (Agency.FIRE_AND_RESCUE, Agency.AMBULANCE),
    "FIR-002-HAZMAT-CHEMICAL-GAS": (Agency.FIRE_AND_RESCUE, Agency.AMBULANCE),
    "FIR-003-ELEVATOR-CONFINED": (Agency.FIRE_AND_RESCUE,),
    "POL-001-DOMESTIC-VIOLENCE": (Agency.POLICE, Agency.AMBULANCE),
    "POL-002-WEAPON-ASSAULT-ROBBERY": (Agency.POLICE, Agency.AMBULANCE),
    "POL-003-MISSING-CHILD": (Agency.POLICE,),
    "RES-001-TRAPPED-COLLAPSE": (Agency.FIRE_AND_RESCUE, Agency.AMBULANCE),
    "DIS-001-FLOOD-LANDSLIDE": (Agency.FIRE_AND_RESCUE, Agency.POLICE),
    "MCI-001-MASS-CASUALTY": (
        Agency.AMBULANCE,
        Agency.POLICE,
        Agency.FIRE_AND_RESCUE,
    ),
    "MH-001-SUICIDE-SELF-HARM": (Agency.POLICE, Agency.AMBULANCE),
}

_STEPS_BY_SOP: dict[str, tuple[PolicyStep, ...]] = {
    "MED-CARDIAC-ARREST-001": _CARDIAC_STEPS,
    "MED-002-BREATHING-DIFFICULTY": _MED002_STEPS,
    "MED-003-CHEST-PAIN": _MED003_STEPS,
    "MED-004-STROKE": _MED004_STEPS,
    "MED-005-CHOKING": _MED005_STEPS,
    "MED-006-SEVERE-BLEEDING": _MED006_STEPS,
    "MED-007-SEIZURE": _MED007_STEPS,
    "MED-008-POISONING-OVERDOSE": _MED008_STEPS,
    "MED-009-BURNS-SCALDS": _MED009_STEPS,
    "MED-010-CHILDBIRTH": _MED010_STEPS,
    "MED-011-DROWNING": _MED011_STEPS,
    "TRA-001-ROAD-TRAFFIC-COLLISION": _ROAD_BRANCHES["casualty_movement"],
    "TRA-002-FALL-HEAD-INJURY": _TRA002_STEPS,
    "FIR-001-BUILDING-FIRE": _FIRE_BRANCHES["evacuate"],
    "FIR-002-HAZMAT-CHEMICAL-GAS": _FIR002_STEPS,
    "FIR-003-ELEVATOR-CONFINED": _FIR003_STEPS,
    "POL-001-DOMESTIC-VIOLENCE": _POL001_STEPS,
    "POL-002-WEAPON-ASSAULT-ROBBERY": _POL002_STEPS,
    "POL-003-MISSING-CHILD": _POL003_STEPS,
    "RES-001-TRAPPED-COLLAPSE": _RES001_STEPS,
    "DIS-001-FLOOD-LANDSLIDE": _DIS001_STEPS,
    "MCI-001-MASS-CASUALTY": _MCI001_STEPS,
    "MH-001-SUICIDE-SELF-HARM": _MH001_STEPS,
}


def _make_policy(sop_id: str, agencies: tuple[Agency, ...]) -> IncidentPolicy:
    if sop_id == "MED-CARDIAC-ARREST-001":
        return IncidentPolicy(
            sop_id=sop_id,
            agencies=agencies,
            coverage=PolicyCoverage.DETAILED,
            steps=_CARDIAC_STEPS,
        )
    if sop_id == "FIR-001-BUILDING-FIRE":
        return IncidentPolicy(
            sop_id=sop_id,
            agencies=agencies,
            coverage=PolicyCoverage.DETAILED,
            steps=_FIRE_BRANCHES["evacuate"],
            branches=tuple(
                PolicyBranch(branch_id=branch_id, steps=steps)
                for branch_id, steps in _FIRE_BRANCHES.items()
            ),
        )
    if sop_id == "TRA-001-ROAD-TRAFFIC-COLLISION":
        return IncidentPolicy(
            sop_id=sop_id,
            agencies=agencies,
            coverage=PolicyCoverage.DETAILED,
            steps=_ROAD_BRANCHES["casualty_movement"],
            branches=tuple(
                PolicyBranch(branch_id=branch_id, steps=steps)
                for branch_id, steps in _ROAD_BRANCHES.items()
            ),
        )
    return IncidentPolicy(
        sop_id=sop_id,
        agencies=agencies,
        coverage=PolicyCoverage.DETAILED,
        steps=_STEPS_BY_SOP[sop_id],
    )


POLICY_REGISTRY: Mapping[str, IncidentPolicy] = MappingProxyType(
    {
        sop_id: _make_policy(sop_id, agencies)
        for sop_id, agencies in _AGENCIES_BY_SOP.items()
    }
)


def get_policy(sop_id: str) -> IncidentPolicy:
    try:
        return POLICY_REGISTRY[sop_id]
    except KeyError as exc:
        raise KeyError(f"No policy mapping for retrievable SOP: {sop_id}") from exc
