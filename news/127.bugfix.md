Fix a deadlock of the `gc.pause` span. A garbage collection can start while its
thread holds the lock of `TracerProvider.get_tracer`, and the hook asked for a
tracer again from the collector: the thread waited for itself forever, and every
other request thread that needed a tracer waited with it. Waitress then stopped
accepting connections, with `total open connections reached the connection
limit` in the log, while the `/live` probe kept answering. The hook now only
notes the pause, and the WSGI filter makes the span at the end of the request.
