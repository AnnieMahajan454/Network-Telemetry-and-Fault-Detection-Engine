from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import AuthenticationError
from app.db.session import SessionLocal
from app.repositories.entities import Repositories
from app.services.auth_service import AuthService
from app.services.realtime import manager

router = APIRouter(tags=["realtime"])


def _authenticate(token: str) -> bool:
    with SessionLocal() as db:
        try:
            AuthService(Repositories(db), get_settings()).user_from_access_token(token)
        except AuthenticationError:
            return False
    return True


@router.websocket("/ws/device-status")
async def device_status(websocket: WebSocket, token: str = Query(...)) -> None:
    """Push channel for device status changes. Browsers cannot set headers on a WebSocket,
    so the access token goes in the `token` query parameter."""
    if not await run_in_threadpool(_authenticate, token):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await manager.connect(websocket)
    try:
        while True:
            if await websocket.receive_text() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
