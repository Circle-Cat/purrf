from backend.dto.base_dto import BaseDto


class LeaveLedgerEntryDto(BaseDto):
    effectiveDate: str
    # The last day of a request's line; equal to effectiveDate for any other.
    endDate: str
    entryType: str
    # Whose rules produced the line, which decides the unit it is read in.
    region: str
    hours: str
    note: str | None = None


class LeaveBalanceDto(BaseDto):
    balanceHours: str
    entries: list[LeaveLedgerEntryDto]


class LeaveLedgerRowDto(BaseDto):
    # None for approved sick or unpaid leave, which has no ledger row.
    leave_ledger_id: int | None
    # The request behind the line, or None for one no request produced.
    leave_request_id: int | None = None
    region: str
    effective_date: str
    # The last day of a request's line; equal to effective_date for any other.
    end_date: str
    user_id: int
    name: str | None = None
    ldap: str | None = None
    entry_type: str
    # What the balance moved by: zero for sick and unpaid leave, whose length is
    # in request_hours.
    hours: str
    request_hours: str | None = None
    note: str | None = None


class LeaveLedgerPersonDto(BaseDto):
    user_id: int
    name: str | None = None
    ldap: str | None = None


class LeaveLedgerPageDto(BaseDto):
    entries: list[LeaveLedgerRowDto]
    # Everyone the ledger lists, for the person filter: including people the
    # engine no longer pays, whose history is still on record.
    people: list[LeaveLedgerPersonDto]
    page: int
    page_size: int
    total_entries: int
