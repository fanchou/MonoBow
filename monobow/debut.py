"""Frozen changes to the attack and the preceding release, without playing ahead."""

from dataclasses import replace

from .listener import GATES
from .steady import prepare_release

FORMAT = "monobow.debut/1"


def signature(n, b):
    s = b.stroke
    return (
        round(n.hz, 3),
        b.angle,
        b.finger,
        b.duration,
        round(s.distance * 1000, 2),
        round(s.speed * 1000, 2),
        round(s.load, 4),
        b.onset,
        s.attack,
        s.accent,
    )


def propose(policy, notes, plan):
    if policy["format"] != FORMAT or policy["gate"] != GATES:
        raise ValueError("Wrong debut policy or listener")
    attacks = {}
    for rule in policy["attacks"]:
        key = tuple(rule["gesture"])
        force, offset = rule["pressure_N"], rule["offset_mm"]
        if key in attacks or not 0.05 <= force <= 0.25 or not abs(offset) <= 8:
            raise ValueError("Unsafe or ambiguous attack")
        attacks[key] = force, offset
    crossings = {tuple(k) for k in policy["crossings"]}
    rolls = {}
    for item in policy.get("rolls", []):
        key = (item["from"], *item["gesture"])
        if key in rolls or not 1 <= item["scale"] <= 1.2:
            raise ValueError("Invalid wrist timing")
        rolls[key] = item["scale"]
    changes = {}
    result = list(plan)
    for i, (note, b) in enumerate(zip(notes, plan, strict=True)):
        change = {}
        key = signature(note, b)
        if key in attacks:
            force, offset = attacks[key]
            distance = b.stroke.distance + offset * 0.001
            if not 0.025 <= distance <= 0.085:
                raise ValueError("Attack outside bowing region")
            b = replace(b, stroke=replace(b.stroke, load=force, distance=distance))
            change.update(pressure_N=force, offset_mm=offset)
        if i and (plan[i - 1].angle, *key) in rolls:
            scale = rolls[plan[i - 1].angle, *key]
            if not getattr(b, "brace", 0) or scale < b.roll_scale:
                raise ValueError("Cannot slow unsupported crossing")
            b = replace(b, roll_scale=scale)
            change["roll_scale"] = scale
        if i + 1 < len(plan):
            nxt = plan[i + 1]
            if (
                (
                    (b.angle, nxt.angle, b.duration) in crossings
                    or (b.angle, nxt.angle) in crossings
                )
                and getattr(nxt, "brace", 0) > 0
                and b.squeeze < nxt.squeeze
            ):
                # Match the next five-finger hold during the final 74 ms of lift.
                b = prepare_release(b, nxt.squeeze, nxt.balance)
                change["release"] = [nxt.squeeze, nxt.balance]
        result[i] = b
        if change:
            changes[str(i + 1)] = change
    return result, changes
