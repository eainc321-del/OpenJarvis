"""External anonymous usage analytics.

Sends anonymized events to PostHog so the OpenJarvis team can measure
setup success, retention, feature usage, and churn — without ever
collecting chat content, prompts, file paths, emails, IPs, or hardware
identifiers.

Distinct from :mod:`openjarvis.telemetry`, which stores local FLOPs and
energy metrics in a SQLite DB and never leaves the machine.

Disable: set ``[analytics] enabled = false`` in ``~/.openjarvis/config.toml``.
Lock off for a whole deployment: set ``OPENJARVIS_DISABLE_ANALYTICS=1``
(or ``DO_NOT_TRACK=1``) in the environment.
"""

from openjarvis.analytics.aggregator import SessionAggregator
from openjarvis.analytics.bridge import EventBridge
from openjarvis.analytics.client import AnalyticsClient
from openjarvis.analytics.identity import (
    analytics_locked_off,
    get_or_create_anon_id,
    is_analytics_enabled,
    reset_anon_id,
)
from openjarvis.analytics.redaction import hash_id, redact

__all__ = [
    "AnalyticsClient",
    "EventBridge",
    "SessionAggregator",
    "analytics_locked_off",
    "get_or_create_anon_id",
    "is_analytics_enabled",
    "reset_anon_id",
    "redact",
    "hash_id",
]
