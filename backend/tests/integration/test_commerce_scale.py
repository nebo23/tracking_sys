"""T18 of the 021-B1.1 matrix: a large synthetic store beside another tenant's store.

An observation, not a limit: it runs only with TRACKING_COMMERCE_MEASURE=1, with the store size
in TRACKING_COMMERCE_MEASURE_ORDERS (default 20,000). It prints one JSON line of measurements
and checks only that every order is read once and posts once; TRACKING_COMMERCE_MEASURE_POST=0
measures the reads only. Nothing contacts Shopify.
"""

# ruff: noqa: F811

import json
import os
import time
from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_commerce_shopify import (
    OTHER,
    SHOP,
    lab,  # noqa: F401
)

from app.models import CommerceTransaction, ConnectorSyncRun, ConnectorUsageRecord, RevenueEvidence
from app.security import now_utc
from app.services import ledger_store

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.environ.get("TRACKING_COMMERCE_MEASURE") != "1",
        reason="Set TRACKING_COMMERCE_MEASURE=1 to record the T18 measurements.",
    ),
]


def test_t18_a_large_store_beside_another_tenant(lab, monkeypatch):
    w = lab.w
    # The 007-B projection's share of the time, apart from the store's own work.
    projecting = {"seconds": 0.0, "calls": 0}
    original = ledger_store.catch_up

    def timed(*args, **kwargs):
        began = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            projecting["seconds"] += time.perf_counter() - began
            projecting["calls"] += 1

    monkeypatch.setattr(ledger_store, "catch_up", timed)
    size = int(os.environ.get("TRACKING_COMMERCE_MEASURE_ORDERS", "20000"))
    now = now_utc()
    started = time.perf_counter()
    lab.store.add_sales(
        SHOP, 5_000_000, size, start=now - timedelta(days=59), end=now - timedelta(hours=1)
    )
    lab.store.add_sales(
        OTHER, 9_000_000, 20, start=now - timedelta(days=5), end=now - timedelta(hours=1)
    )
    seeded = time.perf_counter() - started

    large = lab.connect("owner_a", w.a, w.a1)
    small = lab.connect("owner_b", w.b, w.b1, shop=OTHER)
    passes, reading = 0, time.perf_counter()
    while True:
        passes += 1
        result = lab.worker()
        if not result["sync"]:
            break
        assert passes < 50, result
    reading = time.perf_counter() - reading

    with Session(w.db.migration) as session:
        runs = {
            row.connection_id: row
            for row in session.scalars(
                select(ConnectorSyncRun).where(ConnectorSyncRun.connection_id.in_((large, small)))
            )
        }
        facts = session.scalar(
            select(func.count())
            .select_from(CommerceTransaction)
            .where(CommerceTransaction.connection_id == large)
        )
        usage = session.scalar(
            select(func.count())
            .select_from(ConnectorUsageRecord)
            .where(ConnectorUsageRecord.connection_id == large)
        )
    assert facts == size
    big, other = runs[large], runs[small]
    assert big.status == "succeeded" and other.status == "succeeded"

    measured = {
        "orders": size,
        "seed_seconds": round(seeded, 1),
        "read_seconds": round(reading, 1),
        "worker_passes": passes,
        "large_run_pages": big.pages,
        "large_run_seconds": round((big.finished_at - big.started_at).total_seconds(), 1),
        "usage_records": usage,
        "other_tenant_pages": other.pages,
        "other_tenant_waited_seconds": round(
            (other.started_at - big.started_at).total_seconds(), 1
        ),
        "other_tenant_started_after_large_finished": other.started_at >= big.finished_at,
    }
    if os.environ.get("TRACKING_COMMERCE_MEASURE_POST") == "0":
        print(json.dumps(measured))
        return

    chosen = lab.gateway("owner_a", w.a, w.a1, large, "shopify_payments", "store")
    assert chosen.status_code == 200, chosen.text
    posting = time.perf_counter()
    for _ in range(50):
        result = lab.worker()
        if not result["sync"] and not result.get("ledger"):
            break
    posting = time.perf_counter() - posting
    with Session(w.db.migration) as session:
        evidence = session.scalar(
            select(func.count())
            .select_from(RevenueEvidence)
            .where(RevenueEvidence.client_id == w.a1, RevenueEvidence.intake == "shopify")
        )
    assert evidence == size
    report = lab.revenue()
    assert lab.verified(report)["captured"] == f"{size * 10}.00"

    measured.update(
        post_seconds=round(posting, 1),
        projection_seconds=round(projecting["seconds"], 1),
        projection_calls=projecting["calls"],
    )
    print(json.dumps(measured))
