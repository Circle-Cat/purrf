from backend.dto.base_request_dto import BaseRequestDto


# Request DTO
class MySummaryRequest(BaseRequestDto):
    start_date: str | None = None
    end_date: str | None = None
    # IANA name, such as "Asia/Shanghai", the dates are taken in; UTC if None.
    time_zone: str | None = None
