from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.middleware.rate_limit import limiter

router = APIRouter(tags=["health"])


@router.get("/health")
@limiter.exempt  # load-balancer health checks must never be throttled
def health(db: Session = Depends(get_db)) -> JSONResponse:
    try:
        db.execute(text("SELECT 1"))
        database = "ok"
    except Exception:
        database = "unavailable"
    ok = database == "ok"
    return JSONResponse(
        status_code=200 if ok else 503, content={"status": "ok" if ok else "degraded", "database": database}
    )
