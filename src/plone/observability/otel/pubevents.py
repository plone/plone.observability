"""ZPublisher pubevent subscribers producing a publishing span per request.

The span starts on IPubStart, is attributed on IPubAfterTraversal, and ends on
IPubSuccess/IPubFailure. It is stashed on request.environ because start and end
happen in different subscribers. Catalog and commit spans (started elsewhere
during the request) nest under it because it is made the current context.
After traversal, the root request span of the WSGI filter also gets its route:
the published view (see published_route).
"""

from Acquisition import aq_base
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace import set_span_in_context
from opentelemetry.trace import Status
from opentelemetry.trace import StatusCode
from plone.observability.auth import get_auth_info
from plone.observability.otel import dbcounts
from plone.observability.otel import exclusions
from plone.observability.otel import serverspan
from plone.observability.otel.provider import is_enabled
from plone.observability.otel.provider import TRACER_NAME
from plone.observability.utils import boolean_value

import logging
import os
import re
import types


logger = logging.getLogger(__name__)


def _user_id_enabled():
    return boolean_value(
        os.environ.get("PLONE_OBSERVABILITY_OTEL_USER_ID", ""), default=False
    )


_SPAN_KEY = "plone.observability.otel.publish_span"
_TOKEN_KEY = "plone.observability.otel.publish_token"
_ZODB_BASELINE_KEY = "plone.observability.otel.zodb_baseline"


def on_pub_start(event):
    if not is_enabled():
        return
    if exclusions.is_excluded(event.request.get("PATH_INFO", "")):
        # Excluded path: emit no publish span, and mark the request suppressed so
        # the catalog/zodb/transformchain subscribers skip their spans too (they
        # would otherwise be exported as root spans). Detached in _finish.
        event.request.environ[_TOKEN_KEY] = exclusions.suppress_token()
        return
    tracer = trace.get_tracer(TRACER_NAME)
    span = tracer.start_span("ZPublisher.publish")
    token = otel_context.attach(set_span_in_context(span))
    event.request.environ[_SPAN_KEY] = span
    event.request.environ[_TOKEN_KEY] = token
    event.request.environ[_ZODB_BASELINE_KEY] = dbcounts.read_counts(event.request)


def on_after_traversal(event):
    span = event.request.environ.get(_SPAN_KEY)
    if span is None:
        return
    # Not http.route: that one must be low-cardinality, and a path is not.
    span.set_attribute("url.path", event.request.get("PATH_INFO", ""))
    published = event.request.get("PUBLISHED", None)
    if published is not None:
        span.set_attribute("plone.published", type(published).__name__)
        serverspan.set_route(event.request.environ, published_route(published))


# plone:service registers a service as the view "{METHOD}_{type}_{subtype}_{name}".
_SERVICE_VIEW = re.compile(r"[A-Z]+_[^_]+_[^_]+_(.*)")
# Five generates the resource classes there, numbered in ZCML load order: FileResource9.
_FIVE_GENERATED = "Products.Five.browser.metaconfigure"


def published_route(published):
    """A low-cardinality route for what traversal published.

    The view name that browser:page and plone:service put on the class they
    generate, else the class name. Both are bounded by code and ZCML. Never the
    instance's __name__: an image scale names itself after a UID.
    """
    if isinstance(published, types.MethodType):
        # index_html of an image scale, GET of a resource: route by the object.
        published = published.__self__
    cls = type(aq_base(published))
    class_name = cls.__name__
    if cls.__module__ == _FIVE_GENERATED:
        # An add-on that registers resources earlier would shift the number.
        class_name = class_name.rstrip("0123456789")
    name = vars(cls).get("__name__")
    if not isinstance(name, str) or not name:  # absent, or a __slots__ descriptor
        return class_name
    service = _SERVICE_VIEW.fullmatch(name)
    if service is None:
        return f"@@{name}"
    return service.group(1) or class_name  # the content GET service has no name


def _finish(request, error=None):
    span = request.environ.pop(_SPAN_KEY, None)
    token = request.environ.pop(_TOKEN_KEY, None)
    if token is not None:
        otel_context.detach(token)
    if span is None:
        return
    authenticated, user_id = get_auth_info()
    span.set_attribute("enduser.authenticated", authenticated)
    if authenticated and user_id and _user_id_enabled():
        span.set_attribute("enduser.id", str(user_id))
    before = request.environ.pop(_ZODB_BASELINE_KEY, None)
    dbcounts.annotate(span, before, dbcounts.read_counts(request))
    if error is not None:
        span.set_status(Status(StatusCode.ERROR))
        span.record_exception(error)
    span.end()


def on_pub_success(event):
    _finish(event.request)


def on_pub_failure(event):
    error = event.exc_info[1] if event.exc_info else None
    _finish(event.request, error=error)
