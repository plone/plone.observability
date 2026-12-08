def test_set_route_names_the_span_and_sets_http_route(span_exporter):
    from opentelemetry import trace
    from plone.observability.otel.serverspan import keep
    from plone.observability.otel.serverspan import set_route

    span = trace.get_tracer("test").start_span("GET")
    environ = {}
    keep(environ, span, "GET")
    set_route(environ, "@@search")
    span.end()
    (finished,) = span_exporter.get_finished_spans()
    assert finished.name == "GET @@search"
    assert finished.attributes["http.route"] == "@@search"


def test_set_route_without_server_span_does_nothing():
    from plone.observability.otel.serverspan import set_route

    # No WSGI filter in the pipeline: no span in the environ.
    set_route({"REQUEST_METHOD": "GET"}, "@@search")
