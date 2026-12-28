"""Compile validated cohort filters into a single aggregate SQL statement."""
import math
from pipeline import UNITS

OPS = {"gt": ">", "lt": "<", "eq": "=", "ge": ">=", "le": "<="}
TIMES = {"after": ">", "before": "<", "same": "="}
TABLES = {"diagnosis": "conditions", "drug": "medications",
          "lab": "observations", "observation": "observations"}
EXAMPLE = {"first": {"drug": "metformin", "min_age": 18}, "all": [
    {"diagnosis": "44054006"},
    {"lab": "4548-4", "op": "gt", "value": 5.7, "unit": "%", "when": "after"}
]}


def event(rule, params, anchor=False, relative=False):
    if not isinstance(rule, dict) or len(rule.keys() & TABLES.keys()) != 1:
        raise ValueError
    kind = next(iter(rule.keys() & TABLES.keys()))
    allowed = {kind, "min_age", "max_age"}
    term = rule[kind]
    if not isinstance(term, str) or not term.strip() or len(term) > 128:
        raise ValueError
    term = term.strip()
    where = ["e.code = ?"]
    if kind == "drug":
        if "+" in term:
            raise ValueError
        where = ["instr('+' || e.drug || '+', '+' || ? || '+') > 0"]
        term = term.lower()
    params.append(term)
    if kind == "observation" and term not in UNITS:
        raise ValueError
    if kind == "lab":
        allowed.update(("value", "unit", "op"))
        number = rule["value"]
        if (type(number) not in (int, float) or not math.isfinite(number)
                or UNITS.get(term) != ("numeric", rule["unit"])):
            raise ValueError
        where.append("e.value " + OPS[rule["op"]] + " ?")
        params.append(float(number))
    table = TABLES[kind]
    if anchor:
        # Select the earliest matching event before applying age restrictions.
        base = f"SELECT pid, MIN(day) AS day, MIN(age) AS age FROM {table} e WHERE " + " AND ".join(where)
        base += " GROUP BY pid"
        source = f"({base}) e"
        where = ["1"]
    else:
        source = table + " e"
    for key, op in (("min_age", ">="), ("max_age", "<=")):
        if key in rule:
            age = rule[key]
            if type(age) is not int or not 0 <= age <= 130:
                raise ValueError
            where.append(f"e.age {op} ?")
            params.append(age)
    if rule.get("min_age", 0) > rule.get("max_age", 130):
        raise ValueError
    if relative and "when" in rule:
        allowed.add("when")
        source += " JOIN baseline b ON e.pid=b.pid"
        where.append("e.day " + TIMES[rule["when"]] + " b.day")
    if rule.keys() - allowed:
        raise ValueError
    columns = "e.pid,e.day" if anchor else "e.pid"
    return f"SELECT {columns} FROM {source} WHERE " + " AND ".join(where)


def compile_query(q):
    if not isinstance(q, dict):
        raise ValueError
    if q == {"research": True} and q["research"] is True:
        q = EXAMPLE
    if not q.keys() & {"all", "any", "first"}:
        q = {"all": [q]}
    if q.keys() - {"all", "any", "first"} or ("all" in q and "any" in q):
        raise ValueError
    rules = q.get("all", q.get("any", []))
    if not isinstance(rules, list) or len(rules) > 10:
        raise ValueError
    params = []
    prefix = ""
    parts = []
    if "first" in q:
        prefix = "WITH baseline AS (" + event(q["first"], params, anchor=True) + ") "
        parts.append("SELECT pid FROM baseline")
    if rules:
        joiner = " UNION " if "any" in q else " INTERSECT "
        events = joiner.join(event(r, params, relative=bool(prefix)) for r in rules)
        parts.append("SELECT pid FROM (" + events + ")")
    elif not parts or "any" in q or "all" in q:
        raise ValueError
    return prefix + "SELECT COUNT(DISTINCT pid) FROM (" + " INTERSECT ".join(parts) + ")", params
