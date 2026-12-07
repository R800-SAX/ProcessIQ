import random
from datetime import UTC, datetime, timedelta

import pandas as pd

DEMO_CATALOG = {
    "ecommerce": {
        "name": "Synthetic E-Commerce Order Fulfillment",
        "industry": "ecommerce",
        "sla_seconds": 86400 * 3,  # 72 hours
        "terminal_activities": ["Order Delivered", "Order Cancelled"],
        "description": (
            "Synthetic order-to-delivery log (seed=42, 180 cases). "
            "Injected bottleneck: Warehouse Pick -> Quality Check delay; "
            "rework: Payment Verification retry loop; ~10% incomplete cases."
        ),
    },
    "it_support": {
        "name": "Synthetic IT Incident Resolution",
        "industry": "it_support",
        "sla_seconds": 3600 * 24,  # 24 hours
        "terminal_activities": ["Ticket Closed"],
        "description": (
            "Synthetic IT service desk log (seed=42, 160 cases). "
            "Injected bottleneck: L1 Triage -> L2 Escalation; "
            "rework: Pending Customer -> Investigation loop."
        ),
    },
    "admissions": {
        "name": "Synthetic University Admissions",
        "industry": "admissions",
        "sla_seconds": 86400 * 7,  # 7 days
        "terminal_activities": ["Offer Accepted", "Application Rejected"],
        "description": (
            "Synthetic admissions review log (seed=42, 150 cases). "
            "Injected bottleneck: Document Check -> Committee Review; "
            "rework: Missing Transcript -> Document Check loop."
        ),
    },
}


def generate_demo_dataframe(domain: str, seed: int = 42) -> pd.DataFrame:
    """Generate a deterministic synthetic event log for the given domain."""
    if domain not in DEMO_CATALOG:
        raise ValueError(f"Unsupported demo domain: {domain}")

    rng = random.Random(seed)
    base_time = datetime(2026, 1, 5, 8, 0, 0, tzinfo=UTC)
    rows: list[dict] = []

    if domain == "ecommerce":
        n_cases = 180
        resources = ["Alice", "Bob", "Carol", "Dave", "Eve"]
        depts = ["Payments", "Warehouse", "Logistics"]
        for i in range(1, n_cases + 1):
            case_id = f"ORD-{1000 + i}"
            t = base_time + timedelta(hours=rng.uniform(0, 720))
            dept = rng.choice(depts)
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Order Placed",
                    "timestamp": t.isoformat(),
                    "resource": "System",
                    "department": "Storefront",
                    "cost": round(rng.uniform(5, 15), 2),
                }
            )
            t += timedelta(minutes=rng.uniform(10, 90))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Payment Verified",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(resources[:2]),
                    "department": "Payments",
                    "cost": round(rng.uniform(2, 8), 2),
                }
            )
            # Rework loop (~22%)
            if rng.random() < 0.22:
                t += timedelta(hours=rng.uniform(2, 8))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "Payment Verified",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(resources[:2]),
                        "department": "Payments",
                        "cost": round(rng.uniform(2, 8), 2),
                    }
                )
            if rng.random() < 0.08:
                t += timedelta(hours=rng.uniform(1, 4))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "Order Cancelled",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(resources),
                        "department": dept,
                        "cost": 0.0,
                    }
                )
                continue

            t += timedelta(hours=rng.uniform(1, 6))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Warehouse Pick",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(resources[2:4]),
                    "department": "Warehouse",
                    "cost": round(rng.uniform(8, 20), 2),
                }
            )
            # Injected bottleneck: Warehouse Pick -> Quality Check
            t += timedelta(hours=rng.uniform(14, 48))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Quality Check",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(resources[2:]),
                    "department": "Warehouse",
                    "cost": round(rng.uniform(4, 12), 2),
                }
            )
            # ~10% incomplete cases
            if i % 10 == 0:
                continue

            t += timedelta(hours=rng.uniform(3, 18))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Shipped",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(resources[3:]),
                    "department": "Logistics",
                    "cost": round(rng.uniform(12, 35), 2),
                }
            )
            t += timedelta(hours=rng.uniform(12, 40))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Order Delivered",
                    "timestamp": t.isoformat(),
                    "resource": "Carrier",
                    "department": "Logistics",
                    "cost": 0.0,
                }
            )

    elif domain == "it_support":
        n_cases = 160
        l1 = ["Sam", "Priya", "Liam"]
        l2 = ["Maya", "Noah"]
        for i in range(1, n_cases + 1):
            case_id = f"INC-{2000 + i}"
            t = base_time + timedelta(hours=rng.uniform(0, 500))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Ticket Created",
                    "timestamp": t.isoformat(),
                    "resource": "Portal",
                    "department": "Helpdesk",
                    "cost": 5.0,
                }
            )
            t += timedelta(minutes=rng.uniform(15, 120))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "L1 Triage",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(l1),
                    "department": "L1",
                    "cost": 15.0,
                }
            )
            # Injected bottleneck: L1 Triage -> L2 Escalation (65% escalate)
            if rng.random() < 0.65:
                t += timedelta(hours=rng.uniform(8, 28))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "L2 Escalation",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(l2),
                        "department": "L2",
                        "cost": 45.0,
                    }
                )
            # Rework loop
            if rng.random() < 0.25:
                t += timedelta(hours=rng.uniform(2, 10))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "Pending Customer",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(l1),
                        "department": "L1",
                        "cost": 5.0,
                    }
                )
                t += timedelta(hours=rng.uniform(1, 6))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "L1 Triage",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(l1),
                        "department": "L1",
                        "cost": 15.0,
                    }
                )
            if i % 12 == 0:
                continue
            t += timedelta(hours=rng.uniform(1, 6))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Resolved",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(l1 + l2),
                    "department": "Support",
                    "cost": 10.0,
                }
            )
            t += timedelta(hours=rng.uniform(1, 12))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Ticket Closed",
                    "timestamp": t.isoformat(),
                    "resource": "System",
                    "department": "Helpdesk",
                    "cost": 0.0,
                }
            )

    else:  # admissions
        n_cases = 150
        staff = ["Dr. Rao", "Prof. Chen", "Admin_1", "Admin_2"]
        for i in range(1, n_cases + 1):
            case_id = f"APP-{3000 + i}"
            t = base_time + timedelta(hours=rng.uniform(0, 900))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Application Submitted",
                    "timestamp": t.isoformat(),
                    "resource": "Applicant",
                    "department": "Portal",
                    "cost": 0.0,
                }
            )
            t += timedelta(hours=rng.uniform(6, 36))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Document Check",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(staff[2:]),
                    "department": "Admissions",
                    "cost": 12.0,
                }
            )
            if rng.random() < 0.20:
                t += timedelta(hours=rng.uniform(24, 72))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "Missing Transcript",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(staff[2:]),
                        "department": "Admissions",
                        "cost": 8.0,
                    }
                )
                t += timedelta(hours=rng.uniform(12, 48))
                rows.append(
                    {
                        "case_id": case_id,
                        "activity": "Document Check",
                        "timestamp": t.isoformat(),
                        "resource": rng.choice(staff[2:]),
                        "department": "Admissions",
                        "cost": 12.0,
                    }
                )
            # Injected bottleneck: Document Check -> Committee Review
            t += timedelta(hours=rng.uniform(48, 140))
            rows.append(
                {
                    "case_id": case_id,
                    "activity": "Committee Review",
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(staff[:2]),
                    "department": "Faculty",
                    "cost": 40.0,
                }
            )
            if i % 15 == 0:
                continue
            t += timedelta(hours=rng.uniform(12, 48))
            terminal = "Offer Accepted" if rng.random() < 0.72 else "Application Rejected"
            rows.append(
                {
                    "case_id": case_id,
                    "activity": terminal,
                    "timestamp": t.isoformat(),
                    "resource": rng.choice(staff),
                    "department": "Admissions",
                    "cost": 5.0,
                }
            )

    return pd.DataFrame(rows)
