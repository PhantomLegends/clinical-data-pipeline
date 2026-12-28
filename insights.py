"""Build explanations from the same validated rules used by the count engine."""
from questions import LABELS

COMPARISONS = {"gt":"above", "ge":"at least", "lt":"below", "le":"at most", "eq":"equal to"}


def label(rule):
    if "drug" in rule:
        return rule["drug"]
    if "diagnosis" in rule:
        return LABELS["diagnosis", rule["diagnosis"]]
    code = rule.get("lab", rule.get("observation"))
    if code == "4548-4":
        return "HbA1c"
    return LABELS.get(("lab", code)) or LABELS["observation", code]


def age_text(rule):
    low, high = rule.get("min_age"), rule.get("max_age")
    if low is not None and high is not None:
        return f"aged {low}" if low == high else f"aged {low} to {high}"
    if low is not None:
        return f"aged {low} or older"
    if high is not None:
        return f"aged {high} or younger"
    return ""


def description(rule):
    name = label(rule)
    if "drug" in rule:
        return "a prescription for " + name
    if "diagnosis" in rule:
        return "a recorded diagnosis of " + ("type 2 diabetes" if rule["diagnosis"] == "44054006" else name)
    if "lab" in rule:
        unit = rule["unit"]
        value = str(rule["value"]).removesuffix(".0")
        return f"at least one {name} result {COMPARISONS[rule['op']]} {value}{'' if unit=='%' else ' '}{unit}"
    return "a recorded observation of " + name


def explain(query, total, lookup, population):
    if total < 10:
        raise ValueError
    first = query.get("first")
    rules = query.get("all", query.get("any", []))
    joiner = " or " if "any" in query else " and "
    methods = []
    baseline = []
    if first:
        name = label(first)
        if "drug" in first:
            anchor = f"first {name} prescription"
            methods.append(f"The earliest START date across all recorded {name} prescriptions sets the reference day. Later prescriptions cannot reset it.")
        elif "diagnosis" in first:
            anchor = f"first recorded diagnosis of {name}"
            methods.append(f"The reference day is the earliest diagnosis START date for {name} (code {first['diagnosis']}).")
        else:
            anchor = f"first qualifying {name} observation"
            methods.append("The reference day is the earliest date with " + description(first) + ".")
        age = age_text(first)
        baseline.append("were " + age + " at their " + anchor if age else "had a " + anchor)
        if age:
            methods.append("Age is measured in completed years on that first day, before any privacy date shift.")
    rules = [r for r in rules if not (first and not r.get("when") and
             r == {k:v for k,v in first.items() if k not in ("min_age","max_age")})]
    timed = [r for r in rules if "when" in r]
    regular = [r for r in rules if "when" not in r]
    for rule in rules:
        name = label(rule)
        if "diagnosis" in rule:
            code = rule["diagnosis"]
            detail = ('Type 2 diabetes is recorded as “Diabetes” (SNOMED 44054006).' if code=="44054006"
                      else f'The diagnosis is recorded as “{name}” (code {code}).')
            if not rule.get("when"):
                detail += " A diagnosis on any date qualifies."
            methods.append(detail)
        elif "lab" in rule:
            units = "percent" if rule["unit"] == "%" else rule["unit"]
            methods.append(f"{name} (test code {rule['lab']}) is measured in {units}. " +
                           ("A result exactly at the cutoff is excluded." if rule["op"] in ("gt","lt") else
                            "A result exactly at the cutoff is included."))
        elif "drug" in rule:
            methods.append(f"Prescriptions are matched by the ingredient {name}, including combination products.")
        else:
            methods.append(f"Observation {rule['observation']} counts when recorded, regardless of its value.")
        if "when" in rule:
            side = "later" if rule["when"] == "after" else "earlier"
            methods.append(f"{name} must occur on a strictly {side} calendar day than the {anchor}. Same-day records are excluded. The comparison uses dates as written, without time zone conversion.")
    if timed:
        if regular:
            baseline.append("had " + joiner.join(map(description, regular)))
        comparison = {"first": first}
        if regular:
            comparison["all"] = regular
        denominator = lookup(comparison).get("count")
        outcome = timed[0]
        finding = description(outcome) + " " + outcome["when"] + " their " + anchor
        group = "patients who " + " and ".join(baseline)
        caveat = "Everyone meeting the entry criteria is included, even if no qualifying follow-up was recorded."
        if outcome["when"] == "before":
            caveat = "The comparison group includes patients with no earlier record of the requested event."
        elif "lab" in outcome:
            caveat = f"A patient with no later {label(outcome)} test and a patient whose later results never met the cutoff both fall outside the count. The percentage does not measure treatment effectiveness."
    else:
        denominator = population()
        group = "patients in the synthetic dataset"
        pieces = [description(r) + (" while " + age_text(r) if age_text(r) else "") for r in regular]
        finding = joiner.join(pieces)
        if first:
            finding = "a " + anchor + (" while " + age_text(first) if age_text(first) else "")
            if pieces:
                finding += " and " + joiner.join(pieces)
        caveat = "This describes recorded events in this dataset. A missing record cannot establish that an event never happened."
        if any("drug" in r for r in rules + ([first] if first else [])):
            caveat = "A prescription records a medication order. It cannot establish whether the patient took it."
    if denominator and denominator-total >= 10:
        percent = 100 * total / denominator
        headline = f"{total:,} of {denominator:,} patients ({percent:.1f}%)"
        sentence = f"Of the {denominator:,} {group}, {total:,} ({percent:.1f}%) had {finding}."
    else:
        headline = f"{total:,} patients"
        sentence = f"{total:,} {group} had {finding}."
        if timed:
            caveat = "Only patients with a matching recorded event count."
    methods.append("Each patient counts once, even with repeated qualifying records.")
    return {"headline":headline, "answer":sentence, "methods":methods, "interpretation":caveat}
