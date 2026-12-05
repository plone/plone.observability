"""WSGI middleware + serving-only OTel activation via a PasteDeploy filter."""

from opentelemetry import trace
from opentelemetry.instrumentation.wsgi import get_default_span_name
from opentelemetry.instrumentation.wsgi import OpenTelemetryMiddleware
from plone.observability import rss
from plone.observability.otel import catalog
from plone.observability.otel import exclusions
from plone.observability.otel import instrumentors
from plone.observability.otel import provider
from plone.observability.otel import rendering
from plone.observability.otel import subrequest
from plone.observability.otel import zodb


SERVER_SPAN_KEY = "plone.observability.otel.server_span"


def _method(environ):
    # Without PATH_INFO, the upstream helper gives the method, or HTTP for an unknown one.
    name = get_default_span_name({"REQUEST_METHOD": environ.get("REQUEST_METHOD", "")})
    return name or "HTTP"


def name_server_span(span, environ):
    """Name the request span after the HTTP method alone, until traversal.

    The middleware names it ``"{method} {path}"``. The OpenTelemetry HTTP
    semantic conventions want ``"{method} {http.route}"`` with a low-cardinality
    route, or the method alone when there is none. Zope has no route template,
    and a path gives one span name per URL: collectors that derive metrics from
    span names (the spanmetrics connector) then get one series per URL. The path
    stays in an attribute of the span. After traversal, ``set_route`` adds a
    route built from what Zope published.
    """
    span.update_name(_method(environ))
    # Zope copies the environ into request.environ: set_route finds the span there.
    environ[SERVER_SPAN_KEY] = span


def set_route(environ, route):
    """Name the request span ``"{method} {route}"`` and set ``http.route``.

    Called after traversal (otel/pubevents.py), long after the span started: a
    sampler that reads the name at span start sees the method alone.
    """
    span = environ.get(SERVER_SPAN_KEY)
    if span is None:
        return
    span.set_attribute("http.route", route)
    span.update_name(f"{_method(environ)} {route}")


def make_filter(app, global_conf, **local_conf):
    """PasteDeploy filter: activate tracing (serving only) and wrap the app.

    The bare ``OpenTelemetryMiddleware`` has no excluded-URL support, so we wrap
    it with a path check: excluded requests (e.g. the ``@@metrics`` scrape) skip
    the middleware entirely and get no WSGI server span.
    """
    if provider.is_enabled():
        provider.setup_tracing()
        zodb.register()
        catalog.instrument_catalog()
        subrequest.register()
        rendering.register()
        instrumentors.enable()

    def rss_app(environ, start_response):
        # Runs inside the server span, so the attributes land on it.
        if not rss.enabled():
            return app(environ, start_response)
        start = rss.read()
        try:
            return app(environ, start_response)
        finally:
            rss.annotate(trace.get_current_span(), start, rss.read())

    traced_app = OpenTelemetryMiddleware(rss_app, request_hook=name_server_span)

    def filtered(environ, start_response):
        if exclusions.is_excluded(environ.get("PATH_INFO", "")):
            return app(environ, start_response)
        return traced_app(environ, start_response)

    return filtered
