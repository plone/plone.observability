import gc
import pytest


INFO = {"generation": 1, "collected": 12, "uncollectable": 0}


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")


@pytest.fixture
def registered(monkeypatch, enabled):
    from plone.observability.otel import gcpause

    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_GC_PAUSE_THRESHOLD_MS", "0")
    gcpause.register()
    yield
    gcpause.unregister()


def _pause(duration_ns, threshold_ns=100_000_000):
    """Run one simulated collection of ``duration_ns`` through the hook."""
    from plone.observability.otel.gcpause import GCPauseSpans

    clock = iter([1_000, 1_000 + duration_ns])
    hook = GCPauseSpans(threshold_ns, clock=lambda: next(clock))
    hook.callback("start", INFO)
    hook.callback("stop", INFO)


def _parent():
    from opentelemetry import trace

    return trace.get_tracer("test").start_as_current_span("request")


def _gc_spans(span_exporter):
    return [s for s in span_exporter.get_finished_spans() if s.name == "gc.pause"]


def test_collection_during_request_gives_child_span(span_exporter, registered):
    with _parent() as parent:
        gc.collect()

    spans = _gc_spans(span_exporter)
    assert spans
    span = spans[0]
    assert span.parent.span_id == parent.get_span_context().span_id
    assert span.attributes["gc.generation"] == 2  # gc.collect() is a full collection
    assert "gc.collected" in span.attributes
    assert "gc.uncollectable" in span.attributes
    assert span.end_time >= span.start_time


def test_span_has_the_collection_times(span_exporter, enabled):
    with _parent():
        _pause(250_000_000)

    (span,) = _gc_spans(span_exporter)
    assert span.start_time == 1_000
    assert span.end_time == 1_000 + 250_000_000
    assert span.attributes["gc.generation"] == 1
    assert span.attributes["gc.collected"] == 12


def test_no_span_below_threshold(span_exporter, enabled):
    with _parent():
        _pause(99_000_000)
    assert _gc_spans(span_exporter) == []


def test_no_span_outside_request(span_exporter, enabled):
    _pause(250_000_000)
    assert _gc_spans(span_exporter) == []


def test_no_span_when_disabled(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "0")
    with _parent():
        _pause(250_000_000)
    assert _gc_spans(span_exporter) == []


def test_no_span_when_suppressed(span_exporter, enabled):
    from plone.observability.otel import exclusions

    with _parent():
        token = exclusions.suppress_token()
        try:
            _pause(250_000_000)
        finally:
            exclusions.detach(token)
    assert _gc_spans(span_exporter) == []


def test_stop_without_start_is_ignored(span_exporter, enabled):
    from plone.observability.otel.gcpause import GCPauseSpans

    hook = GCPauseSpans(0)
    with _parent():
        hook.callback("stop", INFO)
    assert _gc_spans(span_exporter) == []


def test_threshold_from_environment(monkeypatch):
    from plone.observability.otel import gcpause

    monkeypatch.delenv("PLONE_OBSERVABILITY_OTEL_GC_PAUSE_THRESHOLD_MS", raising=False)
    assert gcpause.threshold_ms() == 100
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_GC_PAUSE_THRESHOLD_MS", "250")
    assert gcpause.threshold_ms() == 250


def test_register_is_idempotent_and_unregister_removes_hook(enabled):
    from plone.observability.otel import gcpause

    before = len(gc.callbacks)
    gcpause.register()
    gcpause.register()
    assert len(gc.callbacks) == before + 1
    gcpause.unregister()
    assert len(gc.callbacks) == before
    gcpause.unregister()  # no-op when not registered
