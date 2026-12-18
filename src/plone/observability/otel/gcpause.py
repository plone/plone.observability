"""``gc.pause`` span for a long garbage collection during a traced request.

A collection of the cyclic garbage collector holds the GIL: every thread of
the process stops until it ends. Nothing is traced meanwhile, so a long pause
shows in a trace as a gap between spans. A ``gc.callbacks`` hook times each
collection and, past a threshold, records it as a ``gc.pause`` child of the
current span, with its real start and end times.

The span goes to the request of the thread that triggered the collection; the
other threads stopped as well, but their traces only show the gap.
"""

from opentelemetry import trace
from plone.observability.otel import exclusions
from plone.observability.otel.provider import is_enabled
from plone.observability.otel.provider import TRACER_NAME

import gc
import os
import time


SPAN_NAME = "gc.pause"


def threshold_ms():
    return int(os.environ.get("PLONE_OBSERVABILITY_OTEL_GC_PAUSE_THRESHOLD_MS", "100"))


class GCPauseSpans:
    """``gc.callbacks`` hook recording collections past a threshold as spans.

    The collector never runs two collections at once, so the start time needs
    no lock. Below the threshold a collection costs two clock reads.
    """

    def __init__(self, threshold_ns, clock=time.time_ns):
        self.threshold_ns = threshold_ns
        self.clock = clock
        self._start = None

    def callback(self, phase, info):
        if phase == "start":
            self._start = self.clock()
            return
        start, self._start = self._start, None
        if start is None:
            return  # registered during a collection
        end = self.clock()
        if end - start < self.threshold_ns:
            return
        if not is_enabled() or exclusions.is_suppressed():
            return
        if not trace.get_current_span().is_recording():
            return  # outside a traced request: no root span for a collection
        span = trace.get_tracer(TRACER_NAME).start_span(
            SPAN_NAME,
            start_time=start,
            attributes={
                "gc.generation": info["generation"],
                "gc.collected": info["collected"],
                "gc.uncollectable": info["uncollectable"],
            },
        )
        span.end(end_time=end)


_hook = None


def register():
    global _hook
    if _hook is None:
        _hook = GCPauseSpans(threshold_ms() * 1_000_000)
        gc.callbacks.append(_hook.callback)


def unregister():
    global _hook
    if _hook is not None:
        gc.callbacks.remove(_hook.callback)
        _hook = None
