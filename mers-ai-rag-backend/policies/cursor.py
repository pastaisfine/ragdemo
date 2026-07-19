from policies.models import PolicyCursor, PolicyTurn
from policies.registry import get_policy
from policies.selectors import select_fire_branch, select_road_branch


TERMINAL_TEMPLATE_ID = "terminal.simulated_agency_assignment"
_CARDIAC_SOP_ID = "MED-CARDIAC-ARREST-001"
_FIRE_SOP_ID = "FIR-001-BUILDING-FIRE"
_ROAD_SOP_ID = "TRA-001-ROAD-TRAFFIC-COLLISION"


def _terminal_turn(cursor: PolicyCursor) -> PolicyTurn:
    terminal_cursor = cursor.model_copy(update={"terminal": True})
    return PolicyTurn(
        template_id=TERMINAL_TEMPLATE_ID,
        terminal=True,
        cursor=terminal_cursor,
    )


def next_policy_template(
    cursor: PolicyCursor,
    *,
    first_emergency_text: str = "",
    compressions_started_confirmed: bool = False,
) -> PolicyTurn:
    """Return the next immutable policy cursor turn without external I/O."""
    if cursor.terminal:
        return PolicyTurn(template_id=None, terminal=True, cursor=cursor)

    policy = get_policy(cursor.sop_id)

    if cursor.sop_id == _CARDIAC_SOP_ID:
        if cursor.position < len(policy.steps):
            step = policy.steps[cursor.position]
            next_cursor = cursor.model_copy(update={"position": cursor.position + 1})
            return PolicyTurn(template_id=step.template_id, terminal=False, cursor=next_cursor)
        if not compressions_started_confirmed:
            return PolicyTurn(
                template_id=policy.steps[-1].template_id,
                terminal=False,
                cursor=cursor,
            )
        return _terminal_turn(cursor)

    if cursor.sop_id in {_FIRE_SOP_ID, _ROAD_SOP_ID}:
        branch_steps = policy.steps
        if cursor.position == 0:
            branch_id = (
                select_fire_branch(first_emergency_text)
                if cursor.sop_id == _FIRE_SOP_ID
                else select_road_branch(first_emergency_text)
            )
            branch = next(item for item in policy.branches if item.branch_id == branch_id)
            branch_steps = branch.steps
            next_cursor = cursor.model_copy(
                update={"position": 1, "selected_branch": branch_id}
            )
            return PolicyTurn(
                template_id=branch_steps[0].template_id,
                terminal=False,
                cursor=next_cursor,
            )
        # position >= 1: continue the branch selected by the first turn.
        branch = next(
            item for item in policy.branches if item.branch_id == cursor.selected_branch
        )
        branch_steps = branch.steps
        branch_index = cursor.position
        if branch_index < len(branch_steps):
            step = branch_steps[branch_index]
            next_cursor = cursor.model_copy(update={"position": cursor.position + 1})
            return PolicyTurn(template_id=step.template_id, terminal=False, cursor=next_cursor)
        return _terminal_turn(cursor)

    # All other SOPs: generic sequential walk of the authored steps.
    if cursor.position < len(policy.steps):
        step = policy.steps[cursor.position]
        next_cursor = cursor.model_copy(update={"position": cursor.position + 1})
        return PolicyTurn(template_id=step.template_id, terminal=False, cursor=next_cursor)
    return _terminal_turn(cursor)
