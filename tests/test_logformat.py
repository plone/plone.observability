from plone.observability.logformat import TraceContextFormatter

import logging


ALL_FIELDS = "%(otelTraceID)s %(otelSpanID)s %(otelTraceSampled)s [%(otelServiceName)s] %(message)s"

# DEFAULT_LOGGING_FORMAT of opentelemetry-instrumentation-logging, in
# opentelemetry/instrumentation/logging/constants.py.
INSTRUMENTOR_FORMAT = (
    "%(asctime)s %(levelname)s [%(name)s] [%(filename)s:%(lineno)d] "
    "[trace_id=%(otelTraceID)s span_id=%(otelSpanID)s "
    "resource.service.name=%(otelServiceName)s trace_sampled=%(otelTraceSampled)s] "
    "- %(message)s"
)


def _format(fmt="%(otelTraceID)s %(otelSpanID)s %(message)s", **attributes):
    formatter = TraceContextFormatter(fmt)
    record = logging.LogRecord("test", logging.INFO, __file__, 1, "hello", None, None)
    record.__dict__.update(attributes)
    return formatter.format(record)


def _service_name():
    from opentelemetry import trace

    return trace.get_tracer_provider().resource.attributes["service.name"]


def test_formats_ids_of_current_span(span_exporter):
    from opentelemetry import trace

    with trace.get_tracer("test").start_as_current_span("request") as span:
        line = _format()
    context = span.get_span_context()
    assert line == f"{context.trace_id:032x} {context.span_id:016x} hello"


def test_formats_zero_outside_a_span(span_exporter):
    assert _format(ALL_FIELDS) == f"0 0 False [{_service_name()}] hello"


def test_formats_zero_without_opentelemetry(monkeypatch):
    import plone.observability.logformat as logformat

    monkeypatch.setattr(logformat, "_trace_api", lambda: None)
    assert _format(ALL_FIELDS) == "0 0 False [] hello"


def test_keeps_ids_already_on_the_record(span_exporter):
    from opentelemetry import trace

    with trace.get_tracer("test").start_as_current_span("request"):
        line = _format(otelTraceID="a" * 32, otelSpanID="b" * 16)
    assert line == f"{'a' * 32} {'b' * 16} hello"


def test_formats_the_instrumentors_default_format(span_exporter):
    from opentelemetry import trace

    with trace.get_tracer("test").start_as_current_span("request") as span:
        line = _format(INSTRUMENTOR_FORMAT)
    context = span.get_span_context()
    assert (
        f"[trace_id={context.trace_id:032x} span_id={context.span_id:016x} "
        f"resource.service.name={_service_name()} trace_sampled=True] - hello"
    ) in line


def test_formats_ids_of_a_span_that_is_not_sampled():
    from opentelemetry import trace

    context = trace.SpanContext(
        trace_id=0x4BF92F3577B34DA6A3CE929D0E0E4736,
        span_id=0x00F067AA0BA902B7,
        is_remote=True,
        trace_flags=trace.TraceFlags(trace.TraceFlags.DEFAULT),
    )
    with trace.use_span(trace.NonRecordingSpan(context)):
        line = _format("%(otelTraceID)s %(otelSpanID)s %(otelTraceSampled)s")
    assert line == "4bf92f3577b34da6a3ce929d0e0e4736 00f067aa0ba902b7 False"
