class ShopError(Exception):
    """Application failure, mapped to an HTTP response at the API boundary."""

    def __init__(self, status, detail):
        super().__init__(detail["message"])
        self.status_code = status
        self.detail = detail


def fail(code="bad_request", message="参数不合法", status=400):
    raise ShopError(status, dict(code=code, message=message))


def require(x, code="not_found", message="记录不存在", status=404):
    if not x:
        fail(code, message, status)
    return x
