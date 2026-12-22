"""The field dictionary: what may be stored, and in which unit."""
from dataclasses import dataclass

RATING_SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-",
                "B+", "B", "B-", "C+", "C", "C-", "D"]
OUTLOOKS = ["STABLE", "POSITIVE", "NEGATIVE"]
CHOICES = {"RATING": RATING_SCALE, "OUTLOOK": OUTLOOKS, "YESNO": ["YES", "NO"], "SEGMENT": ["MAINBOARD", "SME"]}


@dataclass(frozen=True)
class Field:
    code: str
    label: str
    section: str
    unit: str  # INR, INR_PER_SHARE, SHARES, X (times), PERCENT, TEXT, or a key of CHOICES
    yearly: bool = False
    may_be_negative: bool = False
    critical: bool = True  # must be settled before submission
    peer: bool = False  # one value per listed peer

    @property
    def numeric(self) -> bool:
        return self.unit in {"INR", "INR_PER_SHARE", "SHARES", "X", "COUNT", "PERCENT"}


# "Not applicable" means zero: an offer for sale only has no fresh issue, and there may be no lock-in
ZERO_IF_NONE = {"ISSUE.FRESH_AMOUNT", "CAP.LOCKED_IN_SHARES"}
PROPOSAL = "PROP.APPLICATION_AMOUNT"
SUBSCRIPTION = "PROP.EXPECTED_SUBSCRIPTION"
CONFLICT_FREE, TECH_LED = "COND.NO_CONFLICT", "ISSUER.TECH_LED"
# Texts that a person judges. They now have their own area; older appraisals still hold them as facts, and notes and
# templates may refer to them. For each: the kind of text, and which one, or all together.
MOVED = {"ISSUER.BUSINESS": ("BUSINESS", None), "ISSUER.STRATEGIES": ("STRATEGY", None),
         "RISK.KEY_1": ("RISK", 0), "RISK.KEY_2": ("RISK", 1), "RISK.KEY_3": ("RISK", 2)}
OWN = {PROPOSAL, SUBSCRIPTION, CONFLICT_FREE, TECH_LED}  # the bank's own judgement: needs a reason, not a source page
PEERS = [f"PEER{i}" for i in range(1, 7)]
# The months after the last full year, next to the yearly field each one continues
INTERIM = {"FIN.REV_OPS": "INTERIM.REV_OPS", "FIN.PBT": "INTERIM.PBT", "FIN.PAT": "INTERIM.PAT"}
INTERNAL = {"Exposure", "Proposal", "Conditions", "Memo", "Sign-off"}  # sections built from the bank's own data


def _extra(code, label, section, unit="TEXT", yearly=False, may_be_negative=False):
    """A field the note reports when it is available. Missing it is an exception, not a blocker."""
    return Field(code, label, section, unit, yearly, may_be_negative, critical=False)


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
    _extra("FIN.CFO", "Net cash from operating activities", "Financials", "INR", True, True),
    _extra("FIN.EPS_DILUTED", "Diluted earnings per share", "Financials", "INR_PER_SHARE", True, True),
    _extra("FIN.PBEI", "Profit before exceptional items and tax", "Financials", "INR", True, True),
    _extra("INTERIM.PERIOD", "Period covered", "Since the last full year"),
    _extra("INTERIM.REV_OPS", "Revenue since the last full year", "Since the last full year", "INR"),
    _extra("INTERIM.PBT", "Profit before tax since the last full year", "Since the last full year", "INR", False, True),
    _extra("INTERIM.PAT", "Profit after tax since the last full year", "Since the last full year", "INR", False, True),
    Field("PRICE.LOWER", "Price band: lower", "Issue", "INR_PER_SHARE"),
    Field("PRICE.UPPER", "Price band: upper", "Issue", "INR_PER_SHARE"),
    Field("ISSUE.LOT_SIZE", "Lot size", "Issue", "SHARES"),
    Field("ISSUE.FRESH_AMOUNT", "Fresh issue amount", "Issue", "INR"),
    Field("CAP.PRE_ISSUE_SHARES", "Pre-issue equity shares", "Issue", "SHARES"),
    Field("CAP.PROMOTER_POST_SHARES", "Promoter group shares after the issue", "Issue", "SHARES"),
    Field("CAP.LOCKED_IN_SHARES", "Other holders' locked-in shares", "Issue", "SHARES"),
    Field("ISSUE.SEGMENT", "Listing segment", "Issue", "SEGMENT"),
    _extra("ISSUE.EXCHANGES", "Listing exchanges", "Issue"),
    _extra("ISSUE.REGISTRAR", "Registrar", "Issue"),
    _extra("ISSUE.OPEN_DATE", "Issue opens", "Issue"),
    _extra("ISSUE.CLOSE_DATE", "Issue closes", "Issue"),
    _extra("ISSUE.OFS_SHARES", "Offer for sale shares", "Issue", "SHARES"),
    _extra("ISSUE.LEAD_MANAGERS", "Lead managers", "Issue"),
    _extra("ISSUE.OBJECTS", "Main object of the issue", "Issue"),
    _extra("ISSUE.FACE_VALUE", "Face value per share", "Issue", "INR_PER_SHARE"),
    _extra("ISSUE.RESERVATION", "Category split of the issue", "Issue"),
    _extra("ISSUE.UNDERWRITER", "Underwritten by", "Issue"),
    _extra("ISSUE.LISTING_DATE", "Tentative listing date", "Issue"),
    _extra("CAP.PROMOTER_PRE_SHARES", "Promoter group shares before the issue", "Issue", "SHARES"),
    _extra("ISSUER.BUSINESS", "Business", "Company"),
    _extra("ISSUER.PROMOTERS", "Promoters", "Company"),
    _extra("ISSUER.BOARD", "Board of directors", "Company"),
    _extra("ISSUER.INCORPORATED", "Date of incorporation", "Company"),
    _extra("ISSUER.REG_OFFICE", "Registered and corporate office", "Company"),
    _extra("ISSUER.STRATEGIES", "Key business strategies", "Company"),
    _extra("FIN.CONTINGENT", "Contingent liabilities", "Company", "INR"),
    _extra("RISK.KEY_1", "Key risk 1", "Company"),
    _extra("RISK.KEY_2", "Key risk 2", "Company"),
    _extra("RISK.KEY_3", "Key risk 3", "Company"),
    _extra("ANCHOR.SHARES", "Anchor shares allotted", "Anchor", "SHARES"),
    _extra("ANCHOR.PRICE", "Anchor price", "Anchor", "INR_PER_SHARE"),
    _extra("ANCHOR.TOP_NAME", "Largest anchor investor", "Anchor"),
    _extra("ANCHOR.TOP_SHARES", "Shares of the largest anchor investor", "Anchor", "SHARES"),
    _extra("ANCHOR.MF_SHARES", "Anchor shares to mutual funds", "Anchor", "SHARES"),
    _extra("ANCHOR.TOP5_SHARES", "Shares of the 5 largest anchor investors", "Anchor", "SHARES"),
    _extra("ANCHOR.TOP10_SHARES", "Shares of the 10 largest anchor investors", "Anchor", "SHARES"),
    _extra("ANCHOR.INSURANCE_SHARES", "Anchor shares to domestic insurers", "Anchor", "SHARES"),
    _extra("ANCHOR.MF_SCHEMES", "Mutual fund schemes in the anchor book", "Anchor", "COUNT"),
    _extra("MARKET.GMP", "Grey market premium (unofficial, not to be relied on)", "Market", "INR_PER_SHARE"),
    _extra("MARKET.GMP_DATE", "Grey market premium taken on", "Market"),
    _extra("MARKET.SUBSCRIPTION", "Subscription", "Market", "X"),
    _extra("MARKET.PEER_PE", "Peer average P/E", "Market", "X"),
    *(Field(code, label, "Peers", unit, False, negative, critical=False, peer=True) for code, label, unit, negative in (
        ("PEER.NAME", "Listed peer", "TEXT", False), ("PEER.PE", "Peer P/E", "X", False),
        ("PEER.EPS", "Peer diluted EPS", "INR_PER_SHARE", True), ("PEER.RONW", "Peer return on net worth", "PERCENT", True),
        ("PEER.NAV", "Peer net asset value per share", "INR_PER_SHARE", True))),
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
    Field("CME.ANNUAL_UTILISED", "Outstanding IPO investments in this segment", "Exposure", "INR"),
    Field("CME.TOTAL_EXPOSURE", "Total equity investments", "Exposure", "INR"),
    Field("CME.ALL_FORMS", "Capital market exposure in all forms", "Exposure", "INR"),
    Field("BANK.NET_WORTH", "Bank's net worth", "Exposure", "INR"),
    Field("BANK.CAPITAL_RESERVES", "Bank's paid-up capital and reserves", "Exposure", "INR"),
    _extra("BANK.CAPITAL_FUNDS", "Bank's capital funds (Tier I and Tier II)", "Exposure", "INR"),
    _extra("CME.HOLDINGS", "Current holdings, one per line as name: amount", "Exposure"),
    _extra("MEMO.DATE", "Memo date", "Memo"),
    _extra("MEMO.TO", "Memo to", "Memo"),
    _extra("MEMO.FROM", "Memo from", "Memo"),
    _extra("SIGN.PROPOSED_BY", "Proposed by (name and designation)", "Sign-off"),
    _extra("SIGN.CHECKED_BY", "Checked by (name and designation)", "Sign-off"),
    _extra("SIGN.APPROVED_BY", "Approved by (name and designation)", "Sign-off"),
    _extra("COND.TRACK_RECORD", "Good track record for the years the policy asks", "Conditions", "YESNO"),
    _extra("COND.NO_LEGAL", "No material legal cases against the company", "Conditions", "YESNO"),
    _extra("COND.NO_DEFAULT", "No default in the years the policy asks, and not on the RBI defaulter list", "Conditions", "YESNO"),
    _extra("COND.LISTING", "To be listed on a registered Indian exchange", "Conditions", "YESNO"),
    _extra(CONFLICT_FREE, "No conflict of interest with the bank", "Conditions", "YESNO"),
    _extra(TECH_LED, "The bank treats the company as tech-led", "Conditions", "YESNO"),
    Field(PROPOSAL, "Proposed application amount", "Proposal", "INR"),
    Field(SUBSCRIPTION, "Expected subscription of the bank's category", "Proposal", "X"),
]
FIELDS = {f.code: f for f in _F}


def years(latest_fy: int) -> list[str]:
    """Latest first."""
    return [f"FY{latest_fy - i}" for i in range(3)]


def periods(f: Field, latest_fy: int) -> list[str]:
    return years(latest_fy) if f.yearly else PEERS if f.peer else ["-"]


def when(period: str) -> str:
    """How a period is written for people."""
    return "" if period == "-" else period.replace("PEER", "peer ")


def expected_slots(latest_fy: int) -> list[tuple[str, str]]:
    return [(f.code, p) for f in _F if f.code not in MOVED for p in periods(f, latest_fy)]


def describe(code: str, period: str, reason: str) -> str:
    """For example: 'Profit for the year FY2026: unverified'."""
    return f"{FIELDS[code].label}{'' if period == '-' else ' ' + when(period)}: {reason.lower().replace('_', ' ')}"
