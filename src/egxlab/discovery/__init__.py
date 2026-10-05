"""Source Scout discovery pipeline: adapters -> persistent lead queue -> bounded fetch/extract/admit.

Discovery produces *leads and provenance*, never trading evidence by itself. Network access exists only
in ``transport.HttpTransport``; everything else is deterministic and testable with ``FixtureTransport``.
"""
from egxlab.discovery.adapters import SourceAdapter, default_adapters, resolve_adapter
from egxlab.discovery.models import DiscoveryLead, DiscoveryReport, FetchResult, Lead, LeadStatus, LeadStatusEvent, Limits
from egxlab.discovery.queue import DiscoveryQueue
from egxlab.discovery.runner import main, run_discovery
from egxlab.discovery.transport import FixtureTransport, HttpTransport, Transport

__all__ = ["SourceAdapter", "default_adapters", "resolve_adapter", "DiscoveryLead", "DiscoveryReport", "FetchResult", "Lead", "LeadStatus",
           "LeadStatusEvent", "Limits", "DiscoveryQueue", "main", "run_discovery", "FixtureTransport", "HttpTransport", "Transport"]
