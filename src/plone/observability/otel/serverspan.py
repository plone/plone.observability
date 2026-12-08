"""The root request span, handed from the WSGI filter to the publication events.

The filter's request hook keeps the span in the WSGI environ. Zope copies the
environ into request.environ, where the after-traversal subscriber finds it and
adds the route. This module imports nothing: the ZCML that loads pubevents.py
must not need the filter's dependencies.
"""

SERVER_SPAN_KEY = "plone.observability.otel.server_span"


def keep(environ, span, method):
    """Keep the span and the method it is named after, for ``set_route``."""
    environ[SERVER_SPAN_KEY] = (span, method)


def set_route(environ, route):
    """Name the request span ``"{method} {route}"`` and set ``http.route``.

    Called after traversal (otel/pubevents.py), long after the span started: a
    sampler that reads the name at span start sees the method alone.
    """
    kept = environ.get(SERVER_SPAN_KEY)
    if kept is None:
        return
    span, method = kept
    span.set_attribute("http.route", route)
    span.update_name(f"{method} {route}")
