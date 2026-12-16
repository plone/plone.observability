Add a `gc.pause` span for a garbage collection longer than
`PLONE_OBSERVABILITY_OTEL_GC_PAUSE_THRESHOLD_MS` (100 ms by default) during a
traced request. A collection stops every thread of the process, and nothing is
traced while it runs: a long one used to show in a trace as a gap between
spans. The span fills the gap with the real start and end times of the
collection, and carries its generation and the number of objects it collected.
