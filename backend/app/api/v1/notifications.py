from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import forbid_student, get_current_user, require_permission
from app.crud.notification import get_notifications, get_unread_count, mark_all_read, mark_notification_read
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import NotificationListResponse, NotificationResponse

# The per-user notification bell: homework/leave events for THIS login. The
# school-wide notice board every role reads lives in /notices instead.
router = APIRouter(prefix="/notifications", tags=["Notifications"], dependencies=[Depends(forbid_student)])


@router.get("/", response_model=NotificationListResponse)
def list_my_notifications(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_notification")),
):
    notifications = get_notifications(db, current_user.id, limit=limit)
    return NotificationListResponse(
        unread_count=get_unread_count(db, current_user.id),
        items=[NotificationResponse.model_validate(n) for n in notifications],
    )


@router.get("/unread-count", response_model=dict)
def unread_notification_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_notification")),
):
    return {"unread_count": get_unread_count(db, current_user.id)}


@router.post("/{notification_id}/read", response_model=NotificationResponse)
def mark_notification_as_read(
    notification_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_notification")),
):
    notification = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == current_user.id)
        .first()
    )
    if not notification:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return mark_notification_read(db, notification)


@router.post("/read-all")
def mark_all_notifications_read(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("view_notification")),
):
    mark_all_read(db, current_user.id)
    return {"message": "All notifications marked as read"}
