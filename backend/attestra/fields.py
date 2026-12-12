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
    unit: str  # INR, INR_PER_SHARE, SHARES, X (times), RATING, OUTLOOK, TEXT
    yearly: bool = False
    may_be_negative: bool = False
    critical: bool = True  # must be settled before submission

    @property
    def numeric(self) -> bool:
        return self.unit in {"INR", "INR_PER_SHARE", "SHARES", "X"}


ZERO_IF_NONE = {"ISSUE.FRESH_AMOUNT"}  # an offer for sale only has no fresh issue, so "not applicable" means zero
PROPOSAL = "PROP.APPLICATION_AMOUNT"
INTERNAL = {"Exposure", "Proposal"}  # sections built from the bank's own data


def _extra(code, label, section, unit="TEXT"):
    """A field the note reports when it is available. Missing it is an exception, not a blocker."""
    return Field(code, label, section, unit, critical=False)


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
    _extra("ISSUE.SEGMENT", "Listing segment", "Issue"),
    _extra("ISSUE.OPEN_DATE", "Issue opens", "Issue"),
    _extra("ISSUE.CLOSE_DATE", "Issue closes", "Issue"),
    _extra("ISSUE.OFS_SHARES", "Offer for sale shares", "Issue", "SHARES"),
    _extra("ISSUE.LEAD_MANAGERS", "Lead managers", "Issue"),
    _extra("ISSUE.OBJECTS", "Main object of the issue", "Issue"),
    _extra("ISSUER.BUSINESS", "Business", "Company"),
    _extra("ISSUER.PROMOTERS", "Promoters", "Company"),
    _extra("RISK.KEY_1", "Key risk 1", "Company"),
    _extra("RISK.KEY_2", "Key risk 2", "Company"),
    _extra("RISK.KEY_3", "Key risk 3", "Company"),
    _extra("ANCHOR.SHARES", "Anchor shares allotted", "Anchor", "SHARES"),
    _extra("ANCHOR.PRICE", "Anchor price", "Anchor", "INR_PER_SHARE"),
    _extra("ANCHOR.TOP_NAME", "Largest anchor investor", "Anchor"),
    _extra("ANCHOR.TOP_SHARES", "Shares of the largest anchor investor", "Anchor", "SHARES"),
    _extra("ANCHOR.MF_SHARES", "Anchor shares to mutual funds", "Anchor", "SHARES"),
    _extra("MARKET.SUBSCRIPTION", "Subscription", "Market", "X"),
    _extra("MARKET.PEER_PE", "Peer average P/E", "Market", "X"),
    _extra("RATING.AGENCY", "Rating agency", "Rating"),
    _extra("RATING.DATE", "Rating date", "Rating"),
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
    return f"{FIELDS[code].label}{'' if period == '-' else ' ' + period}: {reason.lower().replace('_', ' ')}"
