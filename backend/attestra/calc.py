"""Deterministic calculation engine.

One expression per metric is parsed once, evaluated here with Decimal, and translated to an Excel
formula by `to_excel`. Agreement between the two proves rendering only. Correctness is checked by
the hand-computed answer key in tests/test_golden.py.
"""
import ast
from dataclasses import dataclass, field
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Context, Decimal, localcontext

from .fields import FIELDS, PEERS, PROPOSAL, SUBSCRIPTION, describe, years

CONTEXT = Context(prec=34, rounding=ROUND_HALF_EVEN)
CASES = ["LOWER", "UPPER"]


@dataclass(frozen=True)
class Value:
    """What the ledger returns for one slot: an eligible value, or the reason there is none."""
    number: Decimal | None = None
    text: str | None = None
    version_id: str | None = None
    reason: str | None = None  # MISSING, NOT_APPLICABLE, UNVERIFIED, REJECTED, CONFLICTED

    @property
    def ok(self) -> bool:
        return self.reason is None


@dataclass(frozen=True)
class Def:
    code: str
    label: str
    unit: str
    scope: str  # YEAR, GROWTH (needs a prior year), CASE (per price), ONCE
    expr: str
    inputs: dict[str, str]
    positive: tuple[str, ...] = ()  # sub-expressions that must be above zero
    note: str = ""
    instead: dict[str, str] = field(default_factory=dict)  # used, and said so, when the first choice is not recorded


@dataclass
class Result:
    code: str
    period: str
    case: str
    status: str  # OK, DIV_BY_ZERO, NOT_MEANINGFUL, MISSING_INPUT, BLOCKED_INPUT
    value: Decimal | None = None
    inputs: list[dict] = field(default_factory=list)
    detail: str = ""

    @property
    def key(self):
        return self.code, self.period, self.case


_PRICE = "PRICE"
DEFS = [
    Def("REV_GROWTH", "Revenue growth", "FRACTION", "GROWTH", "now / prior - 1",
        {"now": "FIN.REV_OPS@t", "prior": "FIN.REV_OPS@t-1"}, ("prior",)),
    Def("PAT_GROWTH", "PAT growth", "FRACTION", "GROWTH", "now / prior - 1",
        {"now": "FIN.PAT@t", "prior": "FIN.PAT@t-1"}, ("prior",)),
    Def("REV_CAGR", "Revenue CAGR, two years", "FRACTION", "ONCE", "sqrt(now / first) - 1",
        {"now": "FIN.REV_OPS@latest", "first": "FIN.REV_OPS@earliest"}, ("now", "first")),
    Def("PAT_CAGR", "PAT CAGR, two years", "FRACTION", "ONCE", "sqrt(now / first) - 1",
        {"now": "FIN.PAT@latest", "first": "FIN.PAT@earliest"}, ("now", "first")),
    Def("EBITDA", "EBITDA", "INR", "YEAR", "pbt + fin_cost + da - other_income",
        {"pbt": "FIN.PBEI@t", "fin_cost": "FIN.FIN_COST@t", "da": "FIN.DA@t", "other_income": "FIN.OTHER_INCOME@t"},
        note="Before exceptional items, excludes other income", instead={"pbt": "FIN.PBT@t"}),
    Def("EBITDA_MARGIN", "EBITDA margin", "FRACTION", "YEAR", "ebitda / revenue",
        {"ebitda": "CALC.EBITDA@t", "revenue": "FIN.REV_OPS@t"}, ("revenue",)),
    Def("PAT_MARGIN", "PAT margin", "FRACTION", "YEAR", "pat / revenue",
        {"pat": "FIN.PAT@t", "revenue": "FIN.REV_OPS@t"}, ("revenue",), "On revenue from operations"),
    Def("DEBT_EQUITY", "Debt / equity", "X", "YEAR", "borrowings / equity",
        {"borrowings": "FIN.BORROWINGS@t", "equity": "FIN.TOTAL_EQUITY@t"}, ("equity",)),
    Def("ROE", "Return on equity", "FRACTION", "YEAR", "pat / equity",
        {"pat": "FIN.PAT@t", "equity": "FIN.TOTAL_EQUITY@t"}, ("equity",), "On closing equity"),
    Def("ROE_AVG", "Return on average equity", "FRACTION", "GROWTH", "pat / ((equity + prior) / 2)",
        {"pat": "FIN.PAT@t", "equity": "FIN.TOTAL_EQUITY@t", "prior": "FIN.TOTAL_EQUITY@t-1"}, ("equity + prior",),
        "On the average of opening and closing equity"),
    Def("ROCE", "Return on capital employed", "FRACTION", "YEAR", "(pbt + fin_cost) / (equity + borrowings)",
        {"pbt": "FIN.PBT@t", "fin_cost": "FIN.FIN_COST@t", "equity": "FIN.TOTAL_EQUITY@t",
         "borrowings": "FIN.BORROWINGS@t"}, ("equity + borrowings",), "Cash is not deducted"),
    Def("FRESH_SHARES", "Fresh issue shares", "SHARES", "CASE", "floor(fresh / price)",
        {"fresh": "ISSUE.FRESH_AMOUNT", "price": _PRICE}, ("price",), "Rounded down; confirm against the RHP"),
    Def("POST_ISSUE_SHARES", "Post-issue shares", "SHARES", "CASE", "pre + fresh",
        {"pre": "CAP.PRE_ISSUE_SHARES", "fresh": "CALC.FRESH_SHARES"}),
    Def("ISSUE_SIZE", "Total issue size", "INR", "CASE", "(fresh + sale) * price",
        {"fresh": "CALC.FRESH_SHARES", "sale": "ISSUE.OFS_SHARES", "price": _PRICE}, (), "Before any employee discount"),
    Def("POST_ISSUE_MCAP", "Post-issue market cap", "INR", "CASE", "shares * price",
        {"shares": "CALC.POST_ISSUE_SHARES", "price": _PRICE}),
    Def("EPS_POST", "Earnings per share", "INR_PER_SHARE", "CASE", "pat / shares",
        {"pat": "FIN.PAT@latest", "shares": "CALC.POST_ISSUE_SHARES"}, ("shares",), "Latest full year, on post-issue shares"),
    Def("BOOK_PER_SHARE", "Book value per share", "INR_PER_SHARE", "ONCE", "equity / shares",
        {"equity": "FIN.TOTAL_EQUITY@latest", "shares": "CAP.PRE_ISSUE_SHARES"}, ("shares",), "Before the issue"),
    Def("PE_POST", "P/E", "X", "CASE", "mcap / pat",
        {"mcap": "CALC.POST_ISSUE_MCAP", "pat": "FIN.PAT@latest"}, ("pat",), "Post-issue, latest full year"),
    Def("PEER_MEDIAN", "Peer median P/E", "X", "ONCE", "median(peers)", {"peers": "PEER.PE@peers"}, (),
        "Of the listed peers with a P/E"),
    Def("PE_PREMIUM", "P/E premium or discount to peers", "FRACTION", "CASE", "pe / peer - 1",
        {"pe": "CALC.PE_POST", "peer": "CALC.PEER_MEDIAN"}, ("peer",), "Against the peer median",
        {"peer": "MARKET.PEER_PE"}),
    Def("LISTING_PREMIUM", "Indicated listing premium", "FRACTION", "CASE", "premium / price",
        {"premium": "MARKET.GMP", "price": _PRICE}, ("price",), "From the grey market: unofficial and volatile"),
    Def("EV", "Enterprise value", "INR", "CASE", "mcap + borrowings - cash",
        {"mcap": "CALC.POST_ISSUE_MCAP", "borrowings": "FIN.BORROWINGS@latest", "cash": "FIN.CASH@latest"},
        note="Fresh issue proceeds are not added to cash"),
    Def("EV_EBITDA", "EV / EBITDA", "X", "CASE", "ev / ebitda",
        {"ev": "CALC.EV", "ebitda": "CALC.EBITDA@latest"}, ("ebitda",)),
    Def("P_S", "Price / sales", "X", "CASE", "mcap / revenue",
        {"mcap": "CALC.POST_ISSUE_MCAP", "revenue": "FIN.REV_OPS@latest"}, ("revenue",)),
    Def("P_B_POST", "Price / book", "X", "CASE", "mcap / (equity + fresh)",
        {"mcap": "CALC.POST_ISSUE_MCAP", "equity": "FIN.TOTAL_EQUITY@latest", "fresh": "ISSUE.FRESH_AMOUNT"},
        ("equity + fresh",), "Book value includes the fresh issue amount"),
    Def("FREE_FLOAT", "Post-issue free float", "FRACTION", "CASE", "(shares - promoter - locked) / shares",
        {"promoter": "CAP.PROMOTER_POST_SHARES", "locked": "CAP.LOCKED_IN_SHARES", "shares": "CALC.POST_ISSUE_SHARES"}, ("shares",),
        "Without the promoter group and locked-in shares"),
    Def("PROPOSED_SHARES", "Shares for the proposed amount", "SHARES", "CASE", "floor(amount / (price * lot)) * lot",
        {"amount": PROPOSAL, "price": _PRICE, "lot": "ISSUE.LOT_SIZE"}, ("price", "lot"), "Whole lots, full allotment"),
    Def("EXPECTED_ALLOTMENT", "Expected allotment", "INR", "ONCE", "amount / times",
        {"amount": PROPOSAL, "times": SUBSCRIPTION}, ("times",), "Assumes allotment in proportion to the subscription"),
    Def("ALLOTTED_SHARES", "Shares expected to be allotted", "SHARES", "CASE", "floor(allotment / (price * lot)) * lot",
        {"allotment": "CALC.EXPECTED_ALLOTMENT", "price": _PRICE, "lot": "ISSUE.LOT_SIZE"}, ("price", "lot"), "Whole lots"),
    Def("BANK_HOLDING", "Bank holding after the issue", "FRACTION", "CASE", "(existing + allotted) / shares",
        {"existing": "BANK.EXISTING_SHARES", "allotted": "CALC.ALLOTTED_SHARES", "shares": "CALC.POST_ISSUE_SHARES"},
        ("shares",), "On the expected allotment"),
    Def("FULL_HOLDING", "Bank holding if fully allotted", "FRACTION", "CASE", "(existing + proposed) / shares",
        {"existing": "BANK.EXISTING_SHARES", "proposed": "CALC.PROPOSED_SHARES", "shares": "CALC.POST_ISSUE_SHARES"},
        ("shares",)),
    Def("ANCHOR_AMOUNT", "Anchor allocation amount", "INR", "ONCE", "shares * price",
        {"shares": "ANCHOR.SHARES", "price": "ANCHOR.PRICE"}),
    Def("ANCHOR_TOP", "Largest anchor investor's share", "FRACTION", "ONCE", "top / total",
        {"top": "ANCHOR.TOP_SHARES", "total": "ANCHOR.SHARES"}, ("total",), "Of the anchor allocation"),
    Def("ANCHOR_MF", "Mutual funds' share", "FRACTION", "ONCE", "funds / total",
        {"funds": "ANCHOR.MF_SHARES", "total": "ANCHOR.SHARES"}, ("total",), "Of the anchor allocation"),
    Def("ANCHOR_TOP5", "Five largest anchor investors", "FRACTION", "ONCE", "top / total",
        {"top": "ANCHOR.TOP5_SHARES", "total": "ANCHOR.SHARES"}, ("total",), "Of the anchor allocation"),
    Def("ANCHOR_TOP10", "Ten largest anchor investors", "FRACTION", "ONCE", "top / total",
        {"top": "ANCHOR.TOP10_SHARES", "total": "ANCHOR.SHARES"}, ("total",), "Of the anchor allocation"),
    Def("ANCHOR_DOMESTIC", "Domestic institutions' share", "FRACTION", "ONCE", "(funds + insurers) / total",
        {"funds": "ANCHOR.MF_SHARES", "insurers": "ANCHOR.INSURANCE_SHARES", "total": "ANCHOR.SHARES"}, ("total",),
        "Mutual funds and domestic insurers"),
]
BY_CODE = {d.code: d for d in DEFS}


def _evaluate(node, names):
    if isinstance(node, ast.Expression):
        return _evaluate(node.body, names)
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return Decimal(node.value)
    if isinstance(node, ast.Name):
        return names[node.id]
    if isinstance(node, ast.BinOp):
        a, b = _evaluate(node.left, names), _evaluate(node.right, names)
        match node.op:
            case ast.Add(): return a + b
            case ast.Sub(): return a - b
            case ast.Mult(): return a * b
            case ast.Div(): return a / b
    if isinstance(node, ast.Call) and node.func.id == "floor":
        return _evaluate(node.args[0], names).to_integral_value(ROUND_FLOOR)
    if isinstance(node, ast.Call) and node.func.id == "sqrt":
        return _evaluate(node.args[0], names).sqrt()
    if isinstance(node, ast.Call) and node.func.id == "median":
        ranked = sorted(names[node.args[0].id])
        return (ranked[(len(ranked) - 1) // 2] + ranked[len(ranked) // 2]) / 2
    raise ValueError(f"Unsupported expression: {ast.dump(node)}")


def to_excel(expr: str, cells: dict[str, str]) -> str:
    def walk(node):
        if isinstance(node, ast.Constant):
            return str(node.value)
        if isinstance(node, ast.Name):
            return cells[node.id]
        if isinstance(node, ast.BinOp):
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}[type(node.op)]
            return f"({walk(node.left)}{op}{walk(node.right)})"
        inner = walk(node.args[0])
        if node.func.id in {"sqrt", "median"}:
            return f"{node.func.id.upper()}({inner})"
        return f"ROUNDDOWN({inner},0)"
    return "=" + walk(ast.parse(expr, mode="eval").body)


def _locate(ref: str, t: int, case: str, periods: list[str]):
    """Turn an input reference into ('fact', code, period) or ('calc', code, period, case)."""
    if ref == _PRICE:
        return "fact", f"PRICE.{case}", "-"
    code, _, when = ref.partition("@")
    period = {"": "-", "t": periods[t] if t < 3 else None, "t-1": periods[t + 1] if t < 2 else None,
              "latest": periods[0], "earliest": periods[2]}[when]
    if code.startswith("CALC."):
        code = code[5:]
        scope = BY_CODE[code].scope
        return ("calc", code, "-", case if scope == "CASE" else "-") if scope in {"CASE", "ONCE"} else ("calc", code, period, "-")
    return "fact", code, period


def compute(values: dict[tuple[str, str], Value], latest_fy: int) -> dict[tuple, Result]:
    periods = years(latest_fy)
    out: dict[tuple, Result] = {}
    for d in DEFS:
        slots = {"YEAR": [(i, "-") for i in range(3)], "GROWTH": [(i, "-") for i in range(2)],
                 "CASE": [(0, c) for c in CASES], "ONCE": [(0, "-")]}[d.scope]
        for t, case in slots:
            result = _one(d, t, case, periods, values, out)
            out[result.key] = result
    return out


def _absent(kind, code, rest, values, done) -> bool:
    if kind == "calc":
        return done[(code, *rest)].status == "MISSING_INPUT"
    return values.get((code, rest[0]), Value(reason="MISSING")).reason in {"MISSING", "NOT_APPLICABLE"}


def _many(name, code, values, names, inputs, problems):
    """One input made of every peer that has a value. A peer without a P/E, such as one making a loss, is left out."""
    numbers = []
    for p in PEERS:
        v = values.get((code, p), Value(reason="MISSING"))
        if v.reason in {"MISSING", "NOT_APPLICABLE"}:
            continue
        inputs.append({"name": name, "kind": "fact", "code": code, "period": p, "version_id": v.version_id})
        if v.ok:
            numbers.append(v.number)
        else:
            problems.append(("BLOCKED_INPUT", describe(code, p, v.reason)))
    if not inputs:
        problems.append(("MISSING_INPUT", f"{FIELDS[code].label}: missing"))
    names[name] = numbers


def _one(d: Def, t, case, periods, values, done) -> Result:
    names, inputs, problems, told = {}, [], [], []
    for name, ref in d.inputs.items():
        if ref.endswith("@peers"):
            _many(name, ref.partition("@")[0], values, names, inputs, problems)
            continue
        kind, code, *rest = _locate(ref, t, case, periods)
        if name in d.instead and _absent(kind, code, rest, values, done):
            kind, code, *rest = _locate(d.instead[name], t, case, periods)
            told.append(f"{FIELDS[code].label} was used, because {'no peer P/E' if code == 'MARKET.PEER_PE' else 'the figure before exceptional items'} is not recorded")
        if kind == "fact":
            v = values.get((code, rest[0]), Value(reason="MISSING"))
            inputs.append({"name": name, "kind": "fact", "code": code, "period": rest[0], "version_id": v.version_id})
            if v.ok:
                names[name] = v.number
            else:
                status = "MISSING_INPUT" if v.reason in {"MISSING", "NOT_APPLICABLE"} else "BLOCKED_INPUT"
                problems.append((status, describe(code, rest[0], v.reason)))
        else:
            r = done[(code, *rest)]
            inputs.append({"name": name, "kind": "calc", "code": code, "period": rest[0], "case": rest[1]})
            if r.status == "OK":
                names[name] = r.value
            else:
                problems.append((r.status, r.detail))
    result = Result(d.code, periods[t] if d.scope in {"YEAR", "GROWTH"} else "-", case, "OK", inputs=inputs)
    if problems:
        order = ["BLOCKED_INPUT", "MISSING_INPUT", "DIV_BY_ZERO", "NOT_MEANINGFUL"]
        result.status = min((p[0] for p in problems), key=order.index)
        result.detail = "; ".join(dict.fromkeys(p[1] for p in problems))
        return result
    with localcontext(CONTEXT):
        for guard in d.positive:
            g = _evaluate(ast.parse(guard, mode="eval"), names)
            if g <= 0:
                result.status = "DIV_BY_ZERO" if g == 0 else "NOT_MEANINGFUL"
                result.detail = f"{guard} is {'zero' if g == 0 else 'negative'}"
                return result
        result.value = _evaluate(ast.parse(d.expr, mode="eval"), names)
    result.detail = "; ".join(told)
    return result
