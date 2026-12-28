"""Local, vocabulary-based English question parser. No external requests."""
import json
import re
from pipeline import ROOT

CAT = json.loads((ROOT / "catalog.json").read_text())
TERMS = {}
LABELS = {}
for kind, items in CAT.items():
    for key in items:
        name = key if kind == "drug" else items[key][0] if kind == "lab" else items[key]
        LABELS[kind, key] = name
        TERMS[name.lower() + " [" + key.lower() + "]"] = (kind, key)
        if name.lower() in TERMS:
            TERMS[name.lower()] = None
        else:
            TERMS[name.lower()] = (kind, key)
        if kind == "diagnosis":
            TERMS.setdefault(name.lower().removesuffix(" (disorder)"), (kind, key))
for alias in ("type 2 diabetes", "type ii diabetes", "t2d"):
    TERMS[alias] = ("diagnosis", "44054006")
for alias, code in {"hba1c":"4548-4", "a1c":"4548-4", "bmi":"39156-5",
                    "ldl":"18262-6", "hdl":"2085-9", "cholesterol":"2093-3",
                    "systolic bp":"8480-6", "diastolic bp":"8462-4"}.items():
    TERMS[alias] = ("lab", code)
PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(TERMS, key=len, reverse=True))) + r")(?!\w)")
OPS = {"above":"gt","over":"gt","greater than":"gt","more than":"gt",">":"gt",
       "below":"lt","under":"lt","less than":"lt","<":"lt","at least":"ge",
       ">=":"ge","at most":"le","<=":"le","equal to":"eq","=":"eq"}
COMPARE = re.compile(r"\s*(?:of |was |is )?(" + "|".join(map(re.escape,sorted(OPS,key=len,reverse=True))) +
                     r")\s*(-?\d+(?:\.\d+)?)")
FILL = set(("how many count number of patients patient people individuals who with had have has been "
            "were was are is did do does the an a their they both either take taking took taken use used "
            "prescribed prescription for received on started starting diagnosed diagnosis test tested tests "
            "result results reading recorded show me at least one ever when date day").split())


def parse(text):
    if not isinstance(text, str) or len(text) > 600 or re.search(r"[#@{};]|\d,\d", text):
        raise ValueError
    text = " ".join(text.lower().strip(" ?.").split())
    def age_limit(match):
        n = int(match[3])
        limit = f"{n-1} or younger" if match[2] == "under" else f"{n+1} or older"
        return match[1] + " aged " + limit

    text = re.sub(r"\b(patients|people|individuals) (?:aged? )?(under|over) (\d+)\b(?: years old)?",
                  age_limit, text)
    text = re.sub(r"\baged (\d+) to (\d+) years old", r"aged \1 to \2", text)
    text = re.sub(r"\b(\d+) years? (?:old )?or (older|younger)", r"\1 or \2", text)
    text = re.sub(r"\bpatients (\d+) or (older|younger)", r"patients aged \1 or \2", text)
    matches = list(PATTERN.finditer(text))
    if not 1 <= len(matches) <= 10:
        raise ValueError
    events, labels, gaps = [], [], []
    end = 0
    for match in matches:
        entry = TERMS[match.group()]
        if not entry:
            raise ValueError
        kind, code = entry
        gaps.append(text[end:match.start()])
        end = match.end()
        rule = {kind: code}
        label = LABELS[kind, code]
        if kind == "lab":
            comp = COMPARE.match(text, end)
            if comp:
                unit = CAT[kind][code][1]
                op, value = comp.groups()
                end = comp.end()
                for suffix in (unit.lower(), unit.lower().replace("[","").replace("]","")):
                    unit_match = re.compile(r"\s*" + re.escape(suffix) + r"(?!\w)").match(text, end)
                    if unit_match:
                        end = unit_match.end()
                        break
                rule.update(op=OPS[op], value=float(value), unit=unit)
                label += f" {op} {value} {unit}"
            else:
                rule = {"observation": code}
                label += " recorded"
        elif kind == "observation":
            label += " recorded"
        elif kind == "drug":
            label += " prescription"
        events.append(rule)
        labels.append(label)
    gaps.append(text[end:])
    age = None
    anchor = None
    relative = {}
    joins = set()
    for i, gap in enumerate(gaps):
        gap = gap.replace(",", " ")
        age_match = re.search(r"\b(?:age[d]? |ages )(\d{1,3})(?: years? old)?\s*(or older|or over|and older|and over|\+|or younger|or under|to \d{1,3})?", gap)
        if age_match:
            if age is not None:
                raise ValueError
            n, suffix = age_match.groups()
            age = {"min_age":int(n)}
            if suffix in ("or younger","or under"):
                age = {"max_age":int(n)}
            elif not suffix or suffix.startswith("to "):
                age["max_age"] = int(suffix[3:]) if suffix else int(n)
            gap = gap[:age_match.start()] + " " + gap[age_match.end():]
        words = gap.split()
        if "first" in words:
            if anchor is not None or i == len(events):
                raise ValueError
            anchor = i
        timing = [w for w in words if w in ("before","after","subsequently","then","later")]
        if timing:
            if len(timing) != 1 or not 0 < i < len(events) or relative:
                raise ValueError
            word = timing[0]
            if word in ("before","after"):
                base, target = i, i-1
            else:
                base, target = i-1, i
            if anchor not in (None, base):
                raise ValueError
            anchor = base
            relative[target] = "before" if word == "before" else "after"
        for w in words:
            if w in ("and", "or"):
                if not 0 < i < len(events):
                    raise ValueError
                joins.add(w)
            elif w not in FILL and w not in timing and w != "first":
                raise ValueError
    if len(joins) > 1 or ("or" in joins and anchor is not None):
        raise ValueError
    if age:
        if anchor is None and len(events) > 1:
            raise ValueError
        idx = anchor if anchor is not None else 0
        events[idx].update(age)
        labels[idx] += " " + " ".join(k.replace("_"," ") + " " + str(v) for k,v in age.items())
    for idx, when in relative.items():
        events[idx]["when"] = when
        labels[idx] += " " + when + " the first event"
    query = {}
    summary = []
    if anchor is not None:
        query["first"] = events.pop(anchor)
        summary.append("First event · " + labels.pop(anchor))
    if events:
        query["any" if "or" in joins else "all"] = events
        summary.extend(("Either · " if "or" in joins else "Required · ") + x for x in labels)
    return query, summary
