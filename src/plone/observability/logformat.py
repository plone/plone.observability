"""Log formatter that writes the current trace context into log lines.

Set it as the ``class`` of a ``logging.config.fileConfig`` formatter, such as
the ``[formatter_*]`` sections of ``wsgi.ini``, and use ``%(otelTraceID)s``,
``%(otelSpanID)s``, ``%(otelTraceSampled)s`` and ``%(otelServiceName)s`` in
its ``format``. ``opentelemetry-instrumentation-logging`` sets the same four
attributes, so a format written for one works with the other. An attribute
already on the record, set by that instrumentor or with ``extra``, is kept.

The formatter reads the current span when it formats a record. A format using
the attributes therefore works from the first log line on: ``fileConfig``
builds the formatter before PasteDeploy loads the ``opentelemetry`` filter and
before Zope starts. Handlers that write directly, such as stream and file
handlers, format in the thread that logs, so a record logged during a request
gets that request's span. Handlers that format later or in another thread,
such as ``QueueHandler`` and ``MemoryHandler``, do not. Outside a span, and
without the ``[opentelemetry]`` extra, both IDs are ``0``.

``opentelemetry.trace`` is imported when the first record is formatted. Its
loggers then do not exist yet when ``fileConfig`` disables the existing ones.
"""

import functools
import logging


INVALID_ID = "0"


class TraceContextFormatter(logging.Formatter):
    """Formatter that sets the trace context attributes on each record."""

    def format(self, record):
        for name, value in _trace_context().items():
            if not hasattr(record, name):
                setattr(record, name, value)
        return super().format(record)


@functools.cache
def _trace_api():
    try:
        from opentelemetry import trace
    except ImportError:  # extra not installed
        return None
    return trace


def _trace_context():
    """Return the attributes the instrumentor sets, for the current span."""
    values = {
        "otelTraceID": INVALID_ID,
        "otelSpanID": INVALID_ID,
        "otelTraceSampled": False,
        "otelServiceName": "",
    }
    trace = _trace_api()
    if trace is None:
        return values
    # Only the SDK's tracer provider has a resource. It is installed by the
    # opentelemetry filter, after the first log lines.
    resource = getattr(trace.get_tracer_provider(), "resource", None)
    if resource is not None:
        values["otelServiceName"] = resource.attributes.get("service.name") or ""
    context = trace.get_current_span().get_span_context()
    if context.is_valid:
        values["otelTraceID"] = trace.format_trace_id(context.trace_id)
        values["otelSpanID"] = trace.format_span_id(context.span_id)
        values["otelTraceSampled"] = context.trace_flags.sampled
    return values
