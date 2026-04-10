"""Alerts REST + WebSocket endpoints."""

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select, update
from sqlalchemy.orm import joinedload

from app.api.deps import CurrentUser, DBSession
from app.core.security import decode_access_token
from app.db.session import async_session_factory
from app.models.alert import Alert
from app.models.user import User
from app.services.ws_manager import manager

router = APIRouter()


def _serialize(alert: Alert) -> dict:
    opp = alert.opportunity
    return {
        "id": str(alert.id),
        "title": alert.title,
        "message": alert.message,
        "alert_type": alert.alert_type.value,
        "is_read": alert.is_read,
        "read_at": alert.read_at.isoformat() if alert.read_at else None,
        "created_at": alert.created_at.isoformat(),
        "opportunity_id": str(alert.opportunity_id) if alert.opportunity_id else None,
        "opportunity": (
            {
                "id": str(opp.id),
                "title": opp.title,
                "naics_code": opp.naics_code,
                "department": opp.department,
                "notice_type": opp.notice_type.value if opp.notice_type else None,
                "response_deadline": (
                    opp.response_deadline.isoformat() if opp.response_deadline else None
                ),
            }
            if opp
            else None
        ),
    }


@router.get("")
async def list_alerts(
    db: DBSession,
    user: CurrentUser,
    limit: int = Query(50, ge=1, le=200),
    only_unread: bool = Query(False),
) -> dict:
    query = (
        select(Alert)
        .options(joinedload(Alert.opportunity))
        .where(Alert.user_id == user.id)
        .order_by(Alert.created_at.desc())
        .limit(limit)
    )
    if only_unread:
        query = query.where(Alert.is_read.is_(False))

    result = await db.execute(query)
    alerts = result.scalars().unique().all()

    unread_result = await db.execute(
        select(func.count())
        .select_from(Alert)
        .where(Alert.user_id == user.id, Alert.is_read.is_(False))
    )
    unread = unread_result.scalar() or 0

    return {
        "items": [_serialize(a) for a in alerts],
        "unread_count": unread,
    }


@router.get("/unread-count")
async def unread_count(db: DBSession, user: CurrentUser) -> dict:
    result = await db.execute(
        select(func.count())
        .select_from(Alert)
        .where(Alert.user_id == user.id, Alert.is_read.is_(False))
    )
    return {"unread_count": result.scalar() or 0}


@router.patch("/{alert_id}/read")
async def mark_read(alert_id: UUID, db: DBSession, user: CurrentUser) -> dict:
    result = await db.execute(
        select(Alert).where(Alert.id == alert_id, Alert.user_id == user.id)
    )
    alert = result.scalar_one_or_none()

    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")

    alert.is_read = True
    alert.read_at = datetime.now(timezone.utc)
    await db.commit()
    return {"detail": "Marked as read."}


@router.post("/mark-all-read")
async def mark_all_read(db: DBSession, user: CurrentUser) -> dict:
    result = await db.execute(
        update(Alert)
        .where(Alert.user_id == user.id, Alert.is_read.is_(False))
        .values(is_read=True, read_at=datetime.now(timezone.utc))
    )
    await db.commit()
    return {"updated": result.rowcount or 0}


@router.delete("/{alert_id}")
async def delete_alert(alert_id: UUID, db: DBSession, user: CurrentUser) -> dict:
    result = await db.execute(
        select(Alert).where(Alert.id == alert_id, Alert.user_id == user.id)
    )
    alert = result.scalar_one_or_none()

    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found.")

    await db.delete(alert)
    await db.commit()
    return {"detail": "Deleted."}


@router.delete("")
async def clear_all(db: DBSession, user: CurrentUser) -> dict:
    result = await db.execute(
        select(Alert).where(Alert.user_id == user.id)
    )
    alerts = result.scalars().all()
    for a in alerts:
        await db.delete(a)
    await db.commit()
    return {"deleted": len(alerts)}


# ── WebSocket ──

@router.websocket("/ws")
async def alerts_websocket(websocket: WebSocket, token: str = Query(...)) -> None:
    """Real-time alert push channel.

    Auth via JWT in query string (browsers can't set headers on WS upgrade).
    """
    user_id = decode_access_token(token)
    if user_id is None:
        await websocket.close(code=4401)
        return

    # Verify user exists and is active
    async with async_session_factory() as db:
        result = await db.execute(select(User).where(User.id == UUID(user_id)))
        user = result.scalar_one_or_none()
        if user is None or not user.is_active:
            await websocket.close(code=4401)
            return

    await manager.connect(user_id, websocket)
    try:
        # Just keep the socket open; the client only needs to receive
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(user_id, websocket)
    except Exception:
        manager.disconnect(user_id, websocket)
        try:
            await websocket.close()
        except Exception:
            pass
