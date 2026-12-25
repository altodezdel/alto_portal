import json

from ..extensions import db
from ..i18n import t
from ..models import Notification, User


def notify(
    user_ids,
    message: str,
    link: str | None = None,
    request_id: int | None = None,
    **params,
) -> None:
    """Create in-app notifications for the given user IDs. Caller commits.

    Pass a translation key prefixed with '@' (e.g. '@notif.new_request', ref=...)
    to store a language-neutral message rendered in each recipient's language.
    Plain strings are stored as-is for backwards compatibility.
    """
    if message.startswith("@"):
        key = message[1:]
        stored = "@i18n:" + json.dumps(
            {"k": key, "p": params}, ensure_ascii=False, separators=(",", ":")
        )
        if len(stored) > 255:
            params = {
                k: t("status_" + v[8:]) if isinstance(v, str) and v.startswith("@status:") else v
                for k, v in params.items()
            }
            stored = t(key, **params)[:255]
    else:
        stored = message[:255]
    for uid in set(user_ids):
        if uid is None:
            continue
        db.session.add(
            Notification(
                user_id=uid,
                request_id=request_id,
                message=stored,
                link=link,
                is_read=False,
            )
        )


def staff_user_ids(exclude_id: int | None = None) -> list[int]:
    q = db.session.query(User.id).filter(User.role.in_(("staff", "admin")), User.is_active.is_(True))
    if exclude_id is not None:
        q = q.filter(User.id != exclude_id)
    return [row[0] for row in q.all()]


def request_link(request_id: int) -> str:
    return f"/portal/requests/{request_id}"


def unread_count_for(user_id: int) -> int:
    return Notification.query.filter_by(user_id=user_id, is_read=False).count()


def recent_for(user_id: int, limit: int = 8) -> list[Notification]:
    return (
        Notification.query.filter_by(user_id=user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
        .all()
    )
