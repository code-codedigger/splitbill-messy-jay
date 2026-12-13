from functools import wraps

from fastapi.responses import JSONResponse


def swallow(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except LookupError:
            return JSONResponse(status_code=404, content={"detail": "group not found"})
        except (ValueError, TypeError):
            return JSONResponse(status_code=422, content={"detail": "invalid request"})
        except Exception:
            return JSONResponse(status_code=500, content={"detail": "something broke"})

    return inner
