"""The field dictionary: what may be stored, and in which unit."""
from dataclasses import dataclass

RATING_SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-",
                "B+", "B", "B-", "C+", "C", "C-", "D"]
OUTLOOKS = ["STABLE", "POSITIVE", "NEGATIVE"]


@dataclass(frozen=True)
class Field:
    code: str
    label: str
    section: str
    unit: str  # INR, INR_PER_SHARE, SHARES, RATING, OUTLOOK, TEXT
    yearly: bool = False
    may_be_negative: bool = False

    @property
    def numeric(self) -> bool:
        return self.unit in {"INR", "INR_PER_SHARE", "SHARES"}


PROPOSAL = "PROP.APPLICATION_AMOUNT"
_F = [
    Field("FIN.REV_OPS", "Revenue from operations", "Financials", "INR", True),
    Field("FIN.OTHER_INCOME", "Other income", "Financials", "INR", True),
    Field("FIN.PBT", "Profit before tax", "Financials", "INR", True, True),
    Field("FIN.FIN_COST", "Finance costs", "Financials", "INR", True),
    Field("FIN.DA", "Depreciation and amortisation", "Financials", "INR", True),
    Field("FIN.PAT", "Profit for the year", "Financials", "INR", True, True),
    Field("FIN.TOTAL_EQUITY", "Total equity", "Financials", "INR", True, True),
    Field("FIN.BORROWINGS", "Total borrowings", "Financials", "INR", True),
    Field("FIN.CASH", "Cash and cash equivalents", "Financials", "INR", True),
    Field("PRICE.LOWER", "Price band: lower", "Issue", "INR_PER_SHARE"),
    Field("PRICE.UPPER", "Price band: upper", "Issue", "INR_PER_SHARE"),
    Field("ISSUE.LOT_SIZE", "Lot size", "Issue", "SHARES"),
    Field("ISSUE.FRESH_AMOUNT", "Fresh issue amount", "Issue", "INR"),
    Field("CAP.PRE_ISSUE_SHARES", "Pre-issue equity shares", "Issue", "SHARES"),
    Field("CAP.PROMOTER_POST_SHARES", "Promoter group shares after the issue", "Issue", "SHARES"),
    Field("RATING.GRADE", "Credit rating", "Rating", "RATING"),
    Field("RATING.OUTLOOK", "Rating outlook", "Rating", "OUTLOOK"),
    Field("ISSUER.INDUSTRY", "Bank's industry classification", "Exposure", "TEXT"),
    Field("ISSUER.GROUP", "Bank's group classification", "Exposure", "TEXT"),
    Field("BANK.EXISTING_SHARES", "Shares the bank already holds", "Exposure", "SHARES"),
    Field("CME.INDUSTRY_EXPOSURE", "Existing industry exposure", "Exposure", "INR"),
    Field("CME.GROUP_EXPOSURE", "Existing group exposure", "Exposure", "INR"),
    Field("CME.ISSUER_EXPOSURE", "Existing issuer exposure", "Exposure", "INR"),
    Field("CME.ANNUAL_UTILISED", "Annual equity limit already used", "Exposure", "INR"),
    Field("CME.TOTAL_EXPOSURE", "Total capital market exposure", "Exposure", "INR"),
    Field(PROPOSAL, "Proposed application amount", "Proposal", "INR"),
]
FIELDS = {f.code: f for f in _F}


def years(latest_fy: int) -> list[str]:
    """Latest first."""
    return [f"FY{latest_fy - i}" for i in range(3)]


def expected_slots(latest_fy: int) -> list[tuple[str, str]]:
    return [(f.code, p) for f in _F for p in (years(latest_fy) if f.yearly else ["-"])]


def describe(code: str, period: str, reason: str) -> str:
    """For example: 'Profit for the year FY2026: unverified'."""
    return f"{FIELDS[code].label}{'' if period == '-' else ' ' + period}: {reason.lower()}"
