"""What each request may contain."""
from typing import Annotated

from pydantic import BaseModel, Field

Box = Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=4, max_length=4)]
Text = Annotated[str, Field(max_length=2000)]


class SignIn(BaseModel):
    name: str = Field(max_length=80)
    password: str = Field(max_length=200)


class Setup(SignIn):
    test_accounts: bool = False
    code: str = Field("", max_length=200)


class NewUser(SignIn):
    role: str


class NewPassword(BaseModel):
    password: str = Field(max_length=200)


class ChangePassword(NewPassword):
    current: str = Field(max_length=200)


class NewAppraisal(BaseModel):
    company: str = Field(min_length=1, max_length=200, pattern=r"\S")
    latest_fy: int = Field(ge=2000, le=2100)


class Cited(BaseModel):
    code: str
    period: str = "-"
    raw: str = Field(max_length=1000)
    scale: str = "UNITS"
    source: str = Field("", max_length=200)
    page: int | None = Field(None, ge=1, le=100000)
    row_label: str = Field("", max_length=200)
    column_header: str = Field("", max_length=200)
    document_id: str | None = None
    box: Box | None = None


class NewFact(Cited):
    base_version: int = 0
    reason: Text = ""


class NotApplicable(BaseModel):
    code: str
    period: str = "-"
    base_version: int = 0
    reason: Text = ""


class PickRequest(BaseModel):
    box: Box


class Span(BaseModel):
    start: Box
    end: Box


class Names(BaseModel):
    names: list[Text] = Field(max_length=100)


class NewPassage(Span):
    kind: str
    document_id: str
    page: int = Field(ge=1, le=100000)


class PassageDecision(BaseModel):
    status: str
    summary: Text = ""
    base_version: int = 0


class PassageDraft(BaseModel):
    base_version: int = 0


class FactDecision(BaseModel):
    verified: bool
    reason: Text = ""


class Resolve(BaseModel):
    choice: str
    rationale: Text
    fact_id: str


class NoteText(BaseModel):
    body: str = Field(max_length=10000)
    base_version: int = 0


class Remark(BaseModel):
    text: Text = ""


class Sign(Remark):
    subject: str


class Approve(Remark):
    content_hash: str


class ScenarioInput(BaseModel):
    amount_crore: str = Field(max_length=30)
    price: str = Field(max_length=30)
    subscription: str = Field(max_length=30)


class NewPack(BaseModel):
    rules: dict[str, dict]
    reason: Text
