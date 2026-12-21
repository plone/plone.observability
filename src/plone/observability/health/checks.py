from plone.observability.interfaces import ILivenessCheck
from plone.observability.interfaces import IReadinessCheck
from plone.observability.metrics.providers.request import progress
from zope.interface import implementer

import logging
import os


logger = logging.getLogger(__name__)


@implementer(IReadinessCheck)
class ZODBReadinessCheck:
    """Verifies that the ZODB is accessible by opening a connection and reading the root.

    The check deliberately goes through ``db.open()``, the path every request
    takes, including ``DB._lock``. A check against the storage alone would
    report ready while requests hang on that lock (zodb-pgjsonb#126).

    When all worker connections are busy, ``db.open()`` creates one beyond
    ``pool-size`` and ZODB logs "DB.open() has N open connections". That is
    harmless: the pool discards the connection with the smallest cache, which
    is the probe's, so warm worker caches survive (#92).
    """

    name = "zodb"

    def __init__(self):
        self.db = None  # Set during startup

    def __call__(self):
        if self.db is None:
            return False, "No database reference available"
        try:
            conn = self.db.open()
            try:
                conn.root()
                return True, "ZODB connection ok"
            finally:
                conn.close()
        except Exception as e:
            logger.warning("ZODB readiness check failed: %s", e)
            return False, f"ZODB connection failed: {e}"


def liveness_stuck_after():
    return float(os.environ.get("PLONE_OBSERVABILITY_LIVENESS_STUCK_AFTER", "600"))


@implementer(ILivenessCheck)
class RequestProgressLivenessCheck:
    """Fails when requests are in progress and none has finished for a while.

    The health server answers from its own thread, so it keeps answering when
    every request thread waits forever, on a deadlock for instance. A busy
    process still finishes requests, even slowly; a stuck one finishes none.

    The requests are those of the ``observability`` WSGI filter. Without the
    filter, no request is ever in progress and the check always passes.
    """

    name = "requests"

    def __call__(self):
        stuck_after = liveness_stuck_after()
        if stuck_after <= 0:
            return True, "disabled"
        stalled, in_progress = progress.stalled()
        if stalled >= stuck_after:
            logger.warning(
                "No request finished for %.0fs, %d in progress: not alive",
                stalled,
                in_progress,
            )
            return (
                False,
                f"no request finished for {stalled:.0f}s, {in_progress} in progress",
            )
        return True, f"{in_progress} in progress"
