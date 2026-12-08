"""Deployment smoke test runner supporting deterministic mock-model CI mode (SPEC-013 §23)."""

import argparse
import asyncio
import json
import time
from uuid import uuid4

import httpx

from src.schemas.ops import SmokeTestCheck, SmokeTestReport


async def run_smoke_suite(
    base_url: str,
    *,
    internal_token: str | None = None,
    mock_model: bool = True,
    transport: httpx.AsyncBaseTransport | None = None,
    poll_timeout_seconds: float = 15.0,
) -> SmokeTestReport:
    """Exercise /healthz, /readyz, incident creation, investigation execution, and RCA retrieval."""
    checks: list[SmokeTestCheck] = []
    headers: dict[str, str] = {}
    if internal_token:
        headers["Authorization"] = f"Bearer {internal_token}"

    client_kwargs: dict = {"base_url": base_url.rstrip("/"), "timeout": 10.0}
    if transport is not None:
        client_kwargs["transport"] = transport

    async with httpx.AsyncClient(**client_kwargs) as client:
        # 1. Liveness probe
        t0 = time.monotonic()
        r_live = await client.get("/healthz")
        checks.append(
            SmokeTestCheck(
                name="liveness_healthz",
                passed=r_live.status_code == 200 and r_live.json().get("status") == "alive",
                detail=f"status={r_live.status_code}",
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )
        )

        # 2. Readiness probe
        t0 = time.monotonic()
        r_ready = await client.get("/readyz")
        checks.append(
            SmokeTestCheck(
                name="readiness_readyz",
                passed=r_ready.status_code == 200 and r_ready.json().get("status") == "ready",
                detail=f"status={r_ready.status_code}",
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )
        )

        # 3. Synthetic incident creation
        t0 = time.monotonic()
        inc_id = f"smoke-inc-{uuid4().hex[:8]}"
        r_inc = await client.post(
            "/api/v1/incidents",
            headers=headers,
            json={
                "incident_id": inc_id,
                "title": "Deployment smoke test latency spike",
                "description": "Synthetic smoke verification incident",
                "severity": "medium",
                "affected_services": ["smoke-service"],
                "time_window": {
                    "start_time": "2026-12-05T17:00:00Z",
                    "end_time": "2026-12-05T17:30:00Z",
                },
            },
        )
        if r_inc.status_code == 201:
            inc_id = r_inc.json().get("data", {}).get("incident_id", inc_id)
        checks.append(
            SmokeTestCheck(
                name="create_synthetic_incident",
                passed=r_inc.status_code == 201,
                detail=f"status={r_inc.status_code}",
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )
        )

        # 4. Start investigation
        t0 = time.monotonic()
        r_inv = await client.post(
            f"/api/v1/incidents/{inc_id}/investigations",
            headers=headers,
            json={"incident_id": inc_id},
        )
        inv_id = ""
        if r_inv.status_code in {200, 202}:
            inv_id = r_inv.json().get("data", {}).get("investigation_id", "")
        checks.append(
            SmokeTestCheck(
                name="start_investigation",
                passed=r_inv.status_code in {200, 202} and bool(inv_id),
                detail=f"status={r_inv.status_code} inv_id={inv_id}",
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )
        )

        # 5. Poll until terminal and retrieve RCA report
        t0 = time.monotonic()
        terminal_ok = False
        report_ok = False
        if inv_id:
            deadline = time.monotonic() + poll_timeout_seconds
            while time.monotonic() < deadline:
                r_get = await client.get(f"/api/v1/investigations/{inv_id}", headers=headers)
                if r_get.status_code == 200:
                    data = r_get.json().get("data", {})
                    if data.get("status") in {"completed", "inconclusive"}:
                        terminal_ok = True
                        r_rep = await client.get(
                            f"/api/v1/investigations/{inv_id}/report", headers=headers
                        )
                        report_ok = r_rep.status_code == 200 and bool(
                            r_rep.json().get("data", {}).get("summary")
                        )
                        break
                await asyncio.sleep(0.05)

        checks.append(
            SmokeTestCheck(
                name="investigation_complete_and_rca_retrieved",
                passed=terminal_ok and report_ok,
                detail=f"terminal={terminal_ok} report={report_ok}",
                duration_ms=(time.monotonic() - t0) * 1000.0,
            )
        )

    return SmokeTestReport(target_url=base_url, mock_model=mock_model, checks=checks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run SentinelAI deployment smoke tests")
    parser.add_argument("--target-url", default="http://127.0.0.1:8000")
    parser.add_argument("--internal-token", default=None)
    parser.add_argument("--mock-model", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)

    report = asyncio.run(
        run_smoke_suite(
            args.target_url,
            internal_token=args.internal_token,
            mock_model=args.mock_model,
        )
    )
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
