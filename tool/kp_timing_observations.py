"""Optional threshold reports sampled at the receiver's own decision.

Content is checked first, then deadline, then actual-payload age. No report is
recorded for an unperformed or unconfigured check. The age report explicitly
assumes a trusted idealised sensor; no timestamp protocol is implemented.
"""

CHECKS = {"deadline": "receiver_deadlines", "received_age": "received_term_max_age"}


def validate_policy(policy):
    if "receiver_timing_observations" not in policy:
        return {}
    reports = policy["receiver_timing_observations"]
    if (
        policy.get("observe_receiver_decisions") is not True
        or not isinstance(reports, dict)
        or not reports
    ):
        raise ValueError(
            "receiver_timing_observations requires own decision memory and a nonempty slot map"
        )
    for slot, names in reports.items():
        if (
            slot not in policy.get("receiver_checks", {})
            or not isinstance(names, list)
            or not names
            or any(not isinstance(n, str) or n not in CHECKS for n in names)
            or len(set(names)) != len(names)
        ):
            raise ValueError(
                "Timing observations require checked slots and unique deadline/received_age reports"
            )
        if any(slot not in policy.get(CHECKS[n], {}) for n in names):
            raise ValueError("Cannot observe an unconfigured timing check")
    return reports


def reports_by_label(active, policy):
    observed = validate_policy(policy)
    result = {}
    for d in (active or {}).get("decisions", []):
        slot = f'{d["session"]}:{d["step"]}'
        if slot not in observed:
            continue
        names = observed[slot]
        if d["outcome"] != "accept":
            continue  # content failure, no timing tests
        passed = {}
        if "deadline" in names:
            passed[slot + ":deadline"] = "pass"
        if "received_age" in names:
            passed[slot + ":received_age"] = "pass"
        result[d["decision_label"]] = passed
        if "timeout_label" in d:
            result[d["timeout_label"]] = (
                {slot + ":deadline": "fail"} if "deadline" in names else {}
            )
        if "age_reject_label" in d:
            result[d["age_reject_label"]] = {
                **({slot + ":deadline": "pass"} if "deadline" in names else {}),
                **({slot + ":received_age": "fail"} if "received_age" in names else {}),
            }
    return result
