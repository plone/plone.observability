# How to add trace IDs to log lines

This guide shows you how to write the trace ID of the current request into every log line.
Use it to go from a trace to the log lines of the same request.
Your log store then finds them with a search for the trace ID.

For the formatter and the attributes it sets, see {ref}`tracing-log-formatter`.

(add-trace-ids-to-log-lines-use-the-formatter)=

## Use the formatter

Set `TraceContextFormatter` as the class of the formatters in the logging part of your `wsgi.ini`.
Add `%(otelTraceID)s` to their format, and `%(otelSpanID)s` if you also want the span.

```ini
[formatter_generic]
class = plone.observability.logformat.TraceContextFormatter
format = %(asctime)s %(levelname)-7.7s [%(name)s:%(lineno)s][%(threadName)s] trace_id=%(otelTraceID)s %(message)s

[formatter_message]
class = plone.observability.logformat.TraceContextFormatter
format = %(message)s trace_id=%(otelTraceID)s
```

`generic` formats the event log and the console.
`message` formats the access log that `translogger` writes.
The ID goes at the end of the access log line, where it does not disturb parsers of the combined log format.

(add-trace-ids-to-log-lines-with-cookiecutter-zope-instance)=

## With cookiecutter-zope-instance

cookiecutter-zope-instance writes `zope.ini` again each time you regenerate the instance.
Changes you make to it by hand are lost.
Set the formatter with `log_format_class` and `log_format_string` in your `instance.yaml` instead.

```yaml
default_context:
    log_format_class: "plone.observability.logformat.TraceContextFormatter"
    log_format_string: "%(asctime)s %(levelname)-7.7s [%(name)s:%(lineno)s][%(threadName)s] trace_id=%(otelTraceID)s %(message)s"
```

Write each `%` once.
The template copies the string into `zope.ini` as it is.

The template uses this formatter for every handler, including the access log.
An access log line then has the layout of an event log line, with the access line as its message.
The separate access log format from {ref}`add-trace-ids-to-log-lines-use-the-formatter` is not available there.

(add-trace-ids-to-log-lines-with-plone-recipe-zope2instance)=

## With plone.recipe.zope2instance

The recipe writes `wsgi.ini` again at each buildout run.
Copy the logging part of its default template into your project, for example as `templates/wsgi-logging.ini`.
The recipe keeps that part in `default_wsgi_logging_ini_template`, in `plone/recipe/zope2instance/recipe.py`.
Change the two formatters in your copy, then point the recipe at it.

```ini
[instance]
recipe = plone.recipe.zope2instance
wsgi-logging-ini-template = ${buildout:directory}/templates/wsgi-logging.ini
```

The recipe refuses `wsgi-logging-ini-template` when `wsgi-ini-template` is also set.
It stops with `ValueError: wsgi_ini_template_path and wsgi_logging_ini_template_path cannot be used together`.
If your buildout already has a `wsgi-ini-template`, for example to add the plone.observability filters to the pipeline, change the two formatters in that template instead.

The recipe fills both templates with Python `%` formatting.
Write each `%` of a log format as `%%`, as the default template does.

```ini
[formatter_generic]
class = plone.observability.logformat.TraceContextFormatter
format = %%(asctime)s %%(levelname)-7.7s [%%(name)s:%%(lineno)s][%%(threadName)s] trace_id=%%(otelTraceID)s %%(message)s

[formatter_message]
class = plone.observability.logformat.TraceContextFormatter
format = %%(message)s trace_id=%%(otelTraceID)s
```

(add-trace-ids-to-log-lines-read-the-ids)=

## Read the IDs

A trace ID has 32 hexadecimal characters and a span ID has 16, as your trace backend shows them.
Both are `0` for a line logged outside a span.
This is the case at startup and for excluded URLs such as the `@@metrics` scrape.

A line can carry the ID of a trace that your trace backend never receives.
The `opentelemetry` filter continues the trace of a request that arrives with a `traceparent` header, even when tracing is off.
The line then shows the trace ID and the span ID of the caller.
A request that the sampler drops also gets IDs, but its spans are never exported.
`%(otelTraceSampled)s` tells these lines apart: it is `True` only when the trace is exported.

The formatter reads the IDs when it formats a line.
A format that uses them works from the first log line on, before the `opentelemetry` filter loads.
It also works without the `opentelemetry` extra.

(add-trace-ids-to-log-lines-find-the-log-lines-of-a-trace)=

## Find the log lines of a trace

Search your log store for the trace ID as a quoted string, for example `"4bf92f3577b34da6a3ce929d0e0e4736"`.
The trace ID alone identifies the request.
Leave out filters on fields that only spans carry, such as `service.name`.

In Grafana, the link from a span to its logs comes from the "Trace to logs" setting of the Tempo data source.
Turn on "Filter by trace ID".
Remove the default `service.name` tag unless your log records carry that field.

```{seealso}
- {ref}`tracing-log-formatter` for the formatter and the attributes it sets.
- {doc}`/how-to/enable-opentelemetry-tracing` to turn tracing on.
```
