# Tracing

OpenTelemetry tracing is an optional extra.
Install it with:

```shell
pip install "plone.observability[opentelemetry]"
```

Tracing is OTel-native: it honors the standard `OTEL_*` environment variables and activates when the extra is installed and an OTLP endpoint is configured.
The environment variables are listed in {doc}`/reference/configuration`.

(tracing-emitted-spans)=

## Emitted spans

| Span | Emitted | Key attributes |
|---|---|---|
| `<method> <route>`, for example `GET @@search`, or `<method>` alone (root request span) | per request, from the WSGI filter | standard HTTP attributes, including the request path, and `http.route` after traversal |
| `ZPublisher.publish` | once per request | `url.path`, `plone.published` (class name of the published object), `enduser.authenticated`, and `enduser.id` when enabled |
| `catalog.searchResults` | per catalog query | `plone.catalog.result_count` |
| `catalog.unrestrictedSearchResults` | per catalog query | `plone.catalog.result_count` |
| `transaction.commit` | per ZODB transaction completion |—|
| `gc.pause` | per garbage collection longer than the threshold, child of the current span | `gc.generation`, `gc.collected`, `gc.uncollectable` |
| `transformchain` | per response-transform phase | `plone.transformchain.transform_count` |
| `transform.<name>` | per transform, child of `transformchain` | `plone.transform.name`, `plone.transform.handler` |
| `subrequest <view>`, or `subrequest` | per `plone.subrequest` render, nested under the active transform span | `http.url`, `http.method`, `http.status_code` |
| `viewletmanager <name>` | per viewlet manager render | `plone.viewletmanager.name`, `plone.viewlet.count` |
| `viewlet <name>` | per viewlet, child of `viewletmanager`, not for the head managers | — |
| `portletcolumn <name>` | per portlet column render | `plone.portletmanager.name` |
| `portlet <name>` | per portlet, child of `portletcolumn` | — |

The name of the root request span is described in {ref}`tracing-root-span-name`.
`<view>` is the last `@@` segment of the subrequest URL, the tile type for a Mosaic tile, such as `@@plone.app.standardtiles.html`.
A URL without one gives the name `subrequest`.
The tile id and the rest of the URL stay in `http.url`.
The `catalog.*` spans cover both standard Plone and plone-pgcatalog.
The `transformchain` spans are emitted only when `plone.transformchain` is installed.
The subrequest span is emitted only when `plone.subrequest` is installed.
The render spans can be turned off with `PLONE_OBSERVABILITY_OTEL_RENDER=0`.
The head viewlet managers (`IHTTPHeaders`, `IHtmlHead`, `IHtmlHeadLinks`, `IScripts`) get a span but no child span per viewlet.
The `gc.pause` span has the start and end times of the collection.
The WSGI filter makes it at the end of the request.
Its threshold is `PLONE_OBSERVABILITY_OTEL_GC_PAUSE_THRESHOLD_MS`, 100 ms by default.
A collection stops every thread of the process, but the span goes only to the request of the thread that triggered it.
The traces of the other requests in progress show a gap without a span.

Tracing requires the `opentelemetry` WSGI filter.
The filter sets up the exporter, opens the root request span, and installs the catalog, commit, garbage collection, subrequest, and render instrumentation.
Without it, no spans are exported.
See {doc}`/how-to/enable-opentelemetry-tracing`.

(tracing-root-span-name)=

## Root request span name

The root request span is named `<method> <route>`, as the OpenTelemetry HTTP semantic conventions ask for server spans.
Zope has no route template.
After traversal, the route is built from what Zope published and also set in `http.route`.

| Published object | Route | Example span names |
|---|---|---|
| browser view, registered with `browser:page` | `@@` and the view name | `GET @@search`, `GET @@document_view` for the default view of a page |
| REST API service, registered with `plone:service` | the service name, or the class name for the unnamed content service | `GET @search`, `GET ContentGet` |
| resource, registered with `browser:resource` or `browser:resourceDirectory` | the class name that Five generates, without its number | `GET FileResource` for `++resource++plone-logo.svg` |
| any other object | its class name | `GET ImageScale` for `@@images`, `GET DefaultAddView` for `++add++Document` |

When Zope publishes a method, such as `index_html` of an image scale, the route comes from the object that holds the method.
View names come from ZCML registrations, and class names come from code.
The route never holds content ids, paths, UIDs, or `++webresource++` hashes.
A path in the name would give collectors that derive metrics from span names, such as the spanmetrics connector, one series per URL.

Requests that end before traversal completes keep the method alone, for example a 404 or a refused login.
The route is added after the span started.
A sampler that reads the name at span start sees the method alone.
The spanmetrics connector and the `tail_sampling` processor see the final name.

Methods outside the standard HTTP list are named `HTTP`, for example `HTTP Folder`.
Zope's WebDAV methods, such as `PROPFIND`, `MKCOL` and `LOCK`, end up there.
With `OTEL_PYTHON_INSTRUMENTATION_HTTP_CAPTURE_ALL_METHODS` set, every method keeps its own name.
By default the path is in `http.target`, the request URI with its query string.
With `OTEL_SEMCONV_STABILITY_OPT_IN=http`, the span carries `url.path` and `url.query` instead.
These attributes are set only when the WSGI server provides `REQUEST_URI` or `RAW_URI`, as waitress does.

(tracing-per-span-zodb-attributes)=

## Per-span ZODB attributes

The `ZPublisher.publish` span (request total), each subrequest span (per-tile delta), and each render span carry per-span ZODB object-load counts:

| Attribute | Meaning |
|---|---|
| `plone.zodb.objects_loaded` | objects materialised (loaded) within the span |
| `plone.zodb.objects_stored` | objects stored within the span |
| `plone.zodb.load_time_ms` | time spent materialising objects (round-trip + decode) |
| `plone.zodb.load_l2_hits` | objects served from zodb-pgjsonb's shared (L2) cache |
| `plone.zodb.load_pg_objects` | objects fetched from PostgreSQL |
| `plone.zodb.load_pg_queries` | PostgreSQL round-trips (queries) |

The last three require zodb-pgjsonb (>= 1.16.0 for `load_pg_queries`).
On other storages they read as 0 (best-effort, no dependency).
`load_pg_objects / load_pg_queries` is objects-per-round-trip: ≈ 1 signals an N+1 pattern.
A ratio ≫ 1 signals well-batched loads (`load_multiple`/`prefetch`).
The ratio makes `prefetch` adoption visible without a wall-time A/B.

(tracing-per-span-memory-attributes)=

## Per-span memory attributes

With `PLONE_OBSERVABILITY_REQUEST_RSS=1`, the root request span and each subrequest span carry the resident set size of the process:

| Attribute | Meaning |
|---|---|
| `plone.process.rss_start_bytes` | resident set size when the span started |
| `plone.process.rss_end_bytes` | resident set size when the application returned or the subrequest finished |
| `plone.process.rss_delta_bytes` | end minus start, negative when the resident set size shrank |

The attributes need `/proc/self/statm` (Linux).
OpenTelemetry has no semantic convention for them.
They use the `plone.` namespace.

(tracing-custom-spans)=

## Custom spans

Application code can open child spans with a dependency-optional helper.
It is a no-op when the extra is not installed.

```python
from plone.observability.spans import start_span

with start_span("myapp.expensive_step", {"items": n}):
    do_work()
```

`start_span(name, attributes=None)` is a context manager.
It opens a child of the currently active span and yields the span object, or `None` when the `opentelemetry` extra is not installed.

(tracing-log-formatter)=

## Log formatter

`plone.observability.logformat.TraceContextFormatter` is a `logging.Formatter` that sets four attributes on each record it formats.
A log format refers to them as `%(otelTraceID)s`, `%(otelSpanID)s`, `%(otelTraceSampled)s`, and `%(otelServiceName)s`.

| Attribute | Value |
|---|---|
| `otelTraceID` | Trace ID of the current span, 32 hexadecimal characters, or `0` outside a span |
| `otelSpanID` | Span ID of the current span, 16 hexadecimal characters, or `0` outside a span |
| `otelTraceSampled` | `True` when the sampler kept the trace and it is exported, `False` otherwise and outside a span |
| `otelServiceName` | `service.name` of the tracer provider's resource, or empty before the `opentelemetry` filter sets tracing up |

The formatter reads the current span when it formats the record.
It is dependency-optional: without the `opentelemetry` extra the IDs are `0`, `otelTraceSampled` is `False`, and `otelServiceName` is empty.
An attribute that is already on the record is kept.
`opentelemetry-instrumentation-logging` sets it when the record is created, and so does `extra` in a logging call.

`opentelemetry-instrumentation-logging` sets the same four attributes.
A format written for one works with the other, including the instrumentor's default format.

Handlers that format a record later or in another thread, such as `QueueHandler` with `QueueListener` or `MemoryHandler`, write `0` or the IDs of another request.
They write the right IDs when the instrumentor set them on the record.

```{seealso}
- {doc}`/how-to/add-trace-ids-to-log-lines` sets the formatter up in `wsgi.ini`.
- {doc}`/how-to/add-custom-spans` walks through instrumenting your own code.
- {doc}`/explanation/tracing` explains why the built-in spans come from Zope events and how tracing relates to metrics.
```
