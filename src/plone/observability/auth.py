"""Authentication detection for tracing (no OTel import).

The request metrics do not use it: the WSGI filter reads REMOTE_USER, which
Zope's publish_module sets with the same test.
"""

from AccessControl.SecurityManagement import getSecurityManager


def get_auth_info():
    """Return (authenticated: bool, user_id: str | None) for the current context.

    Uses CMFCore's anonymous semantics: a request is anonymous when there is no
    user or the user's name is the Zope/PAS "Anonymous User".
    """
    user = getSecurityManager().getUser()
    if user is None or user.getUserName() == "Anonymous User":
        return False, None
    return True, user.getId()
