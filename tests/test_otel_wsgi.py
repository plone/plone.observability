def test_make_filter_creates_server_span(span_exporter):
    from plone.observability.otel.wsgi import make_filter

    def app(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    wrapped = make_filter(app, {})
    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/",
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
        "wsgi.url_scheme": "http",
    }
    body = b"".join(wrapped(environ, lambda status, headers, exc=None: None))
    assert body == b"ok"

    spans = span_exporter.get_finished_spans()
    assert any(s.kind.name == "SERVER" for s in spans)


def test_make_filter_excludes_metrics_path(span_exporter):
    from plone.observability.otel.wsgi import make_filter

    def app(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    wrapped = make_filter(app, {})
    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/Plone/@@metrics",
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
        "wsgi.url_scheme": "http",
    }
    body = b"".join(wrapped(environ, lambda status, headers, exc=None: None))
    assert body == b"ok"
    # the scrape endpoint is excluded -> no WSGI server span at all
    spans = span_exporter.get_finished_spans()
    assert not any(s.kind.name == "SERVER" for s in spans)


def test_make_filter_activates_when_enabled(monkeypatch):
    from plone.observability.otel import catalog
    from plone.observability.otel import gcpause
    from plone.observability.otel import provider
    from plone.observability.otel import wsgi
    from plone.observability.otel import zodb

    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    calls = []
    monkeypatch.setattr(provider, "setup_tracing", lambda: calls.append("setup"))
    monkeypatch.setattr(zodb, "register", lambda: calls.append("zodb"))
    monkeypatch.setattr(gcpause, "register", lambda: calls.append("gcpause"))
    monkeypatch.setattr(catalog, "instrument_catalog", lambda: calls.append("catalog"))

    app = object()
    wrapped = wsgi.make_filter(app, {})
    assert calls == ["setup", "zodb", "gcpause", "catalog"]
    assert wrapped is not app  # wrapped by OpenTelemetryMiddleware


def test_make_filter_flushes_gc_pauses_of_the_request(span_exporter, monkeypatch):
    from plone.observability.otel.gcpause import GCPauseSpans
    from plone.observability.otel.wsgi import make_filter

    clock = iter([1_000, 1_000 + 250_000_000])
    hook = GCPauseSpans(100_000_000, clock=lambda: next(clock))
    info = {"generation": 2, "collected": 3, "uncollectable": 0}

    def app(environ, start_response):
        hook.callback("start", info)  # a long collection during the request
        hook.callback("stop", info)
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/",
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
        "wsgi.url_scheme": "http",
    }
    # Built with tracing off, so it installs no real hook or wrapper for the
    # rest of the session; the hook above checks the switch when it runs.
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "0")
    wrapped = make_filter(app, {})
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    b"".join(wrapped(environ, lambda status, headers, exc=None: None))

    spans = span_exporter.get_finished_spans()
    server = next(s for s in spans if s.kind.name == "SERVER")
    (pause,) = [s for s in spans if s.name == "gc.pause"]
    assert pause.parent.span_id == server.context.span_id


def test_make_filter_skips_activation_when_disabled(monkeypatch):
    from plone.observability.otel import provider
    from plone.observability.otel import wsgi

    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "0")
    calls = []
    monkeypatch.setattr(provider, "setup_tracing", lambda: calls.append("setup"))
    wsgi.make_filter(object(), {})
    assert calls == []


def _server_span_name(span_exporter, method, path):
    from plone.observability.otel.wsgi import make_filter

    def app(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    environ = {
        "REQUEST_METHOD": method,
        "PATH_INFO": path,
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
        "wsgi.url_scheme": "http",
    }
    b"".join(make_filter(app, {})(environ, lambda status, headers, exc=None: None))
    return next(
        s.name for s in span_exporter.get_finished_spans() if s.kind.name == "SERVER"
    )


def test_server_span_name_has_no_path(span_exporter):
    # One name per URL would give span-to-metrics connectors one series per URL.
    path = (
        "/VirtualHostBase/https/example.org:443/Plone/VirtualHostRoot"
        "/++webresource++9ff7b2fc-bb60-5b7e-a094-49a1fe46d833/++plone++facetednavigation/faceted-edit.min.js"
    )
    assert _server_span_name(span_exporter, "GET", path) == "GET"


def test_server_span_name_of_unknown_method(span_exporter, monkeypatch):
    # With this variable set, every method keeps its own name.
    monkeypatch.delenv(
        "OTEL_PYTHON_INSTRUMENTATION_HTTP_CAPTURE_ALL_METHODS", raising=False
    )
    assert _server_span_name(span_exporter, "PROPFIND", "/Plone") == "HTTP"


def test_name_server_span_keeps_the_span_for_the_route(span_exporter):
    from opentelemetry import trace
    from plone.observability.otel.serverspan import set_route
    from plone.observability.otel.wsgi import name_server_span

    span = trace.get_tracer("test").start_span("GET /Plone/@@search")
    environ = {"REQUEST_METHOD": "GET"}
    name_server_span(span, environ)
    set_route(environ, "@@search")
    span.end()
    (finished,) = span_exporter.get_finished_spans()
    assert finished.name == "GET @@search"


def test_route_of_unknown_method(span_exporter, monkeypatch):
    from opentelemetry import trace
    from plone.observability.otel.serverspan import set_route
    from plone.observability.otel.wsgi import name_server_span

    monkeypatch.delenv(
        "OTEL_PYTHON_INSTRUMENTATION_HTTP_CAPTURE_ALL_METHODS", raising=False
    )
    span = trace.get_tracer("test").start_span("PROPFIND /Plone")
    environ = {"REQUEST_METHOD": "PROPFIND"}
    name_server_span(span, environ)
    set_route(environ, "Folder")
    span.end()
    (finished,) = span_exporter.get_finished_spans()
    assert finished.name == "HTTP Folder"
