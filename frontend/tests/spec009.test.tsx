import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SafeExternalLink } from "@/components/common/SafeExternalLink";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PartialDataBanner,
} from "@/components/common/StateViews";
import { HypothesisComparison } from "@/components/investigations/HypothesisComparison";
import { RCAReportViewer } from "@/components/investigations/RCAReportViewer";
import { ReviewFeedbackPanel } from "@/components/investigations/ReviewFeedbackPanel";
import { apiClient, ApiClientError } from "@/lib/api/client";
import { parseSseBlock, subscribeInvestigationEvents } from "@/lib/events/sse";
import { isSafeHttpUrl } from "@/lib/utilities/url";
import {
  IncidentSchema,
  InvestigationStateSchema,
  RCAReportSchema,
  SSEEventEnvelopeSchema,
  type Hypothesis,
  type InvestigationState,
  type RCAReport,
} from "@/lib/validation/schemas";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function makeHypothesis(overrides: Partial<Hypothesis> = {}): Hypothesis {
  return {
    hypothesis_id: "hyp-1",
    schema_version: "1.0",
    statement: "Connection pool exhaustion on checkout-api",
    rationale: "Loki logs show upstream connect timeouts to postgres.",
    claim_type: "hypothesis",
    confidence: 0.82,
    confidence_rationale: "Supported by 3 log and metric items.",
    supporting_evidence_ids: ["ev-log-1", "ev-metric-1"],
    contradicting_evidence_ids: ["ev-trace-1"],
    missing_evidence: ["Postgres max_connections metric"],
    ...overrides,
  };
}

function makeReport(overrides: Partial<RCAReport> = {}): RCAReport {
  return {
    report_id: "rep-inv-1-v1",
    schema_version: "1.0",
    version: 1,
    superseded: false,
    incident_id: "inc-1",
    investigation_id: "inv-1",
    summary: "Root cause identified as DB pool exhaustion.",
    affected_services: ["checkout-api", "postgres"],
    incident_timeline: [
      {
        timestamp: "2026-12-08T10:00:00Z",
        description: "Pool exhausted",
        evidence_ids: ["ev-log-1"],
      },
    ],
    observed_facts: ["500 errors spiked on checkout-api"],
    ranked_hypotheses: [makeHypothesis()],
    supporting_evidence_ids: ["ev-log-1"],
    contradicting_evidence_ids: [],
    confidence_assessment: "Heuristic confidence 0.82 based on 3 items.",
    uncertainty_notes: ["Deployment diff unavailable"],
    recommended_next_steps: ["Increase pool size", "Add circuit breaker"],
    review_status: "pending_review",
    inconclusive: false,
    generated_at: "2026-12-08T10:05:00Z",
    ...overrides,
  };
}

function makeInvestigation(overrides: Partial<InvestigationState> = {}): InvestigationState {
  const report = makeReport();
  return {
    investigation_id: "inv-1",
    incident: {
      incident_id: "inc-1",
      title: "Checkout 500s",
      description: "Elevated error rate",
      severity: "critical",
      affected_services: ["checkout-api"],
      time_window: {
        start_time: "2026-12-08T09:45:00Z",
        end_time: "2026-12-08T10:00:00Z",
      },
      metadata: {},
    },
    status: "waiting_for_review",
    current_step: "awaiting_human_review",
    iteration: 1,
    tool_calls_used: 3,
    evidence: [],
    hypotheses: [makeHypothesis()],
    provider_errors: [],
    report,
    report_versions: [report],
    reviews: [],
    review_cycles_used: 0,
    failure_reason: null,
    started_at: "2026-12-08T10:00:00Z",
    completed_at: null,
    created_at: "2026-12-08T10:00:00Z",
    updated_at: "2026-12-08T10:05:00Z",
    ...overrides,
  };
}

function makeSseStream(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
}

describe("SPEC-009 v1.1 Frontend Test Suite", () => {
  describe("TC-S9-01: Zod schemas, isSafeHttpUrl, and Idempotency-Key on POST", () => {
    it("validates IncidentSchema, InvestigationStateSchema, SSEEventEnvelopeSchema, RCAReportSchema", () => {
      const validIncident = {
        incident_id: "inc-1",
        title: "Latency spike",
        description: "P99 > 3s",
        severity: "high",
        status: "open",
        time_window: {
          start_time: "2026-12-08T10:00:00Z",
          end_time: "2026-12-08T10:15:00Z",
        },
        affected_services: ["checkout-api"],
        tags: ["prod"],
        metadata: {},
        created_at: "2026-12-08T10:00:00Z",
        updated_at: "2026-12-08T10:00:00Z",
      };
      expect(IncidentSchema.safeParse(validIncident).success).toBe(true);
      expect(IncidentSchema.safeParse({ ...validIncident, severity: "invalid" }).success).toBe(
        false
      );

      const inv = makeInvestigation();
      expect(InvestigationStateSchema.safeParse(inv).success).toBe(true);
      expect(InvestigationStateSchema.safeParse({ ...inv, iteration: -1 }).success).toBe(false);

      const env = {
        event_id: "evt-1",
        event_version: "1.0" as const,
        investigation_id: "inv-1",
        correlation_id: "corr-1",
        sequence_id: 1,
        timestamp: "2026-12-08T10:00:00Z",
        type: "evidence_collected",
        data: { count: 2 },
      };
      expect(SSEEventEnvelopeSchema.safeParse(env).success).toBe(true);
      expect(SSEEventEnvelopeSchema.safeParse({ ...env, event_version: "2.0" }).success).toBe(
        false
      );

      const report = makeReport();
      expect(RCAReportSchema.safeParse(report).success).toBe(true);
      expect(RCAReportSchema.safeParse({ ...report, version: 0 }).success).toBe(false);
    });

    it("enforces http:/https: allowlist in isSafeHttpUrl", () => {
      expect(isSafeHttpUrl("https://grafana.internal/explore")).toBe(true);
      expect(isSafeHttpUrl("http://localhost:3000/test")).toBe(true);
      expect(isSafeHttpUrl("javascript:alert(1)")).toBe(false);
      expect(isSafeHttpUrl("data:text/html,<script>alert(1)</script>")).toBe(false);
      expect(isSafeHttpUrl("vbscript:msgbox(1)")).toBe(false);
      expect(isSafeHttpUrl("")).toBe(false);
      expect(isSafeHttpUrl(null)).toBe(false);
      expect(isSafeHttpUrl("not-a-url")).toBe(false);
    });

    it("attaches Idempotency-Key header on POST requests in apiClient", async () => {
      const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: {
              incident_id: "inc-new",
              title: "Test",
              description: "",
              severity: "medium",
              status: "open",
              time_window: {
                start_time: "2026-12-08T10:00:00Z",
                end_time: "2026-12-08T10:15:00Z",
              },
              affected_services: [],
              tags: [],
              metadata: {},
              created_at: "2026-12-08T10:00:00Z",
              updated_at: "2026-12-08T10:00:00Z",
            },
            meta: { request_id: "req-1", correlation_id: "corr-1" },
          }),
          { status: 201, headers: { "Content-Type": "application/json" } }
        )
      );

      await apiClient.createIncident(
        {
          title: "Test",
          description: "",
          severity: "medium",
          time_window: {
            start_time: "2026-12-08T10:00:00Z",
            end_time: "2026-12-08T10:15:00Z",
          },
          affected_services: [],
          tags: [],
        },
        "explicit-idem-key-123"
      );

      expect(fetchMock).toHaveBeenCalledTimes(1);
      const init = fetchMock.mock.calls[0][1] as RequestInit;
      const headers = new Headers(init.headers);
      expect(headers.get("Idempotency-Key")).toBe("explicit-idem-key-123");
      expect(headers.get("Content-Type")).toBe("application/json");
    });
  });

  describe("TC-S9-02: parseSseBlock and subscribeInvestigationEvents", () => {
    it("parses SSE blocks and ignores comments/empty blocks", () => {
      expect(parseSseBlock(": heartbeat\n\n")).toBeNull();
      const parsed = parseSseBlock(
        'id: 42\nevent: evidence_collected\ndata: {"sequence_id": 42}\n'
      );
      expect(parsed).toEqual({
        id: "42",
        event: "evidence_collected",
        data: '{"sequence_id": 42}',
      });
    });

    it("sends Last-Event-ID on reconnect, deduplicates sequence_id, and handles resync_required", async () => {
      const event1 = {
        event_id: "e1",
        event_version: "1.0",
        investigation_id: "inv-1",
        correlation_id: "c1",
        sequence_id: 1,
        timestamp: "2026-12-08T10:00:00Z",
        type: "step",
        data: {},
      };
      const resyncPayload = { reason: "retention_expired", latest_sequence_id: 10 };

      let callCount = 0;
      const seenHeaders: Record<string, string>[] = [];
      let unsubscribe: (() => void) | null = null;

      vi.spyOn(globalThis, "fetch").mockImplementation(async (_url, init) => {
        callCount += 1;
        seenHeaders.push((init?.headers ?? {}) as Record<string, string>);
        if (callCount === 1) {
          // First connection emits seq=1 twice (duplicate) and closes
          const block = `id: 1\nevent: step\ndata: ${JSON.stringify(event1)}\n\n`;
          return new Response(makeSseStream([block, block]), { status: 200 });
        }
        if (callCount === 2) {
          // Second connection should have Last-Event-ID: 1, then emits resync_required
          const resyncBlock = `id: 2\nevent: resync_required\ndata: ${JSON.stringify(
            resyncPayload
          )}\n\n`;
          return new Response(makeSseStream([resyncBlock]), { status: 200 });
        }
        // Third connection after resync_required should have reset Last-Event-ID
        unsubscribe?.();
        return new Response(makeSseStream([]), { status: 200 });
      });

      const onEvent = vi.fn();
      const onResyncRequired = vi.fn();

      unsubscribe = subscribeInvestigationEvents({
        investigationId: "inv-1",
        maxRetries: 5,
        onEvent,
        onResyncRequired,
      });

      await waitFor(
        () => {
          expect(callCount).toBeGreaterThanOrEqual(3);
        },
        { timeout: 5000 }
      );

      // Deduplicated: event1 with sequence_id 1 only delivered once
      expect(onEvent).toHaveBeenCalledTimes(1);
      // Resync triggered
      expect(onResyncRequired).toHaveBeenCalledWith(resyncPayload);
      // 1st call has no Last-Event-ID, 2nd call has Last-Event-ID: 1, 3rd call reset (no Last-Event-ID)
      expect(seenHeaders[0]["Last-Event-ID"]).toBeUndefined();
      expect(seenHeaders[1]["Last-Event-ID"]).toBe("1");
      expect(seenHeaders[2]["Last-Event-ID"]).toBeUndefined();
    });

    it("invokes onAuthError on 401/403 and never calls POST .../cancel on unmount abort", async () => {
      const fetchMock = vi
        .spyOn(globalThis, "fetch")
        .mockResolvedValueOnce(new Response("Unauthorized", { status: 401 }));

      const onAuthError = vi.fn();
      const onStatusChange = vi.fn();

      const unsubscribe = subscribeInvestigationEvents({
        investigationId: "inv-auth",
        onEvent: vi.fn(),
        onResyncRequired: vi.fn(),
        onAuthError,
        onStatusChange,
      });

      await waitFor(() => {
        expect(onAuthError).toHaveBeenCalledWith(401);
      });
      expect(onStatusChange).toHaveBeenCalledWith("unavailable");

      unsubscribe();
      // Ensure no POST .../cancel was ever called
      const cancelCalls = fetchMock.mock.calls.filter(([url]) =>
        String(url).includes("/cancel")
      );
      expect(cancelCalls).toHaveLength(0);
    });
  });

  describe("TC-S9-03: Component rendering", () => {
    it("renders LoadingState, EmptyState, ErrorState, and PartialDataBanner", () => {
      render(<LoadingState label="Loading investigations..." />);
      expect(screen.getByRole("status")).toHaveTextContent("Loading investigations...");

      render(<EmptyState title="No items" description="Nothing found." />);
      expect(screen.getByText("No items")).toBeInTheDocument();

      const onRetry = vi.fn();
      render(<ErrorState message="Backend unavailable" onRetry={onRetry} />);
      expect(screen.getByRole("alert")).toHaveTextContent("Backend unavailable");
      fireEvent.click(screen.getByRole("button", { name: /retry/i }));
      expect(onRetry).toHaveBeenCalledTimes(1);

      render(
        <PartialDataBanner
          items={[{ provider: "tempo", error_code: "timeout", message: "Tempo timed out" }]}
        />
      );
      expect(screen.getByText(/Tempo timed out/i)).toBeInTheDocument();
    });

    it("renders HypothesisComparison with supporting, contradicting, missing evidence and heuristic label", () => {
      const onSelectEvidence = vi.fn();
      render(
        <HypothesisComparison
          hypotheses={[makeHypothesis()]}
          onSelectEvidence={onSelectEvidence}
        />
      );

      expect(screen.getByText(/Heuristic Support: 82%/i)).toBeInTheDocument();
      expect(screen.getByText(/Supporting Evidence:/i)).toBeInTheDocument();
      expect(screen.getByText(/Contradicting Evidence:/i)).toBeInTheDocument();
      expect(screen.getByText(/Missing Evidence \(Unknowns\):/i)).toBeInTheDocument();
      expect(screen.getByText("Postgres max_connections metric")).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: "ev-log-1" }));
      expect(onSelectEvidence).toHaveBeenCalledWith("ev-log-1");
    });

    it("renders RCAReportViewer sections, superseded badge, and inconclusive badge", () => {
      const report = makeReport({ superseded: true, inconclusive: true });
      render(<RCAReportViewer investigationId="inv-1" reports={[report]} />);

      expect(screen.getByText("Superseded Historical Version")).toBeInTheDocument();
      expect(screen.getByText("Inconclusive Outcome")).toBeInTheDocument();
      expect(screen.getByText("1. Summary")).toBeInTheDocument();
      expect(screen.getByText("2. Affected Services")).toBeInTheDocument();
      expect(screen.getByText("3. Incident Timeline")).toBeInTheDocument();
      expect(screen.getByText("4. Observed Facts")).toBeInTheDocument();
      expect(screen.getByText("5. Ranked Hypotheses")).toBeInTheDocument();
      expect(screen.getByText("6. Supporting Evidence")).toBeInTheDocument();
      expect(screen.getByText("7. Contradicting Evidence")).toBeInTheDocument();
      expect(screen.getByText("8–9. Confidence, Uncertainty & Limitations")).toBeInTheDocument();
      expect(screen.getByText("10. Recommended Next Steps")).toBeInTheDocument();
    });
  });

  describe("TC-S9-04: XSS & URL security", () => {
    it("SafeExternalLink blocks javascript: URLs and allows https: URLs", () => {
      const { container } = render(
        <div>
          <SafeExternalLink href="javascript:alert(1)" label="Evil Link" />
          <SafeExternalLink href="https://grafana.example.com/d/1" label="Safe Link" />
        </div>
      );

      const links = container.querySelectorAll("a");
      expect(links).toHaveLength(1);
      expect(links[0]).toHaveAttribute("href", "https://grafana.example.com/d/1");
      expect(links[0]).toHaveAttribute("rel", "noopener noreferrer");
      expect(screen.getByText("Evil Link").tagName).toBe("SPAN");
    });

    it("RCAReportViewer renders <script>alert(1)</script> as inert text", () => {
      const report = makeReport({
        summary: "Malicious payload <script>alert(1)</script> in summary",
      });
      const { container } = render(
        <RCAReportViewer investigationId="inv-1" reports={[report]} />
      );

      expect(container.querySelector("script")).toBeNull();
      expect(container.textContent).toContain("<script>alert(1)</script>");
    });
  });

  describe("TC-S9-05: ReviewFeedbackPanel", () => {
    it("enforces max_review_cycles = 3 by disabling needs_more_investigation", () => {
      const inv = makeInvestigation({ review_cycles_used: 3 });
      render(<ReviewFeedbackPanel investigation={inv} onUpdated={vi.fn()} />);

      const option = screen.getByRole("option", {
        name: /Request Additional Investigation/i,
      }) as HTMLOptionElement;
      expect(option.disabled).toBe(true);
    });

    it("displays 409 Conflict error on stale report_version review submission", async () => {
      vi.spyOn(apiClient, "submitReview").mockRejectedValueOnce(
        new ApiClientError(409, "conflict", "Report version mismatch")
      );

      const inv = makeInvestigation({ review_cycles_used: 0 });
      render(<ReviewFeedbackPanel investigation={inv} onUpdated={vi.fn()} />);

      fireEvent.click(screen.getByRole("button", { name: /Submit Review/i }));

      await waitFor(() => {
        expect(screen.getByText(/Conflict \(409\): Report version mismatch/i)).toBeInTheDocument();
      });
    });

    it("submits non-mutating feedback separately via POST .../feedback", async () => {
      const submitFeedbackSpy = vi.spyOn(apiClient, "submitFeedback").mockResolvedValueOnce({
        feedback_id: "fb-1",
        investigation_id: "inv-1",
        report_id: "rep-inv-1-v1",
        report_version: 1,
        category: "general",
        rating: "positive",
        comments: "Helpful RCA",
        submitted_at: "2026-12-08T10:10:00Z",
      });
      const submitReviewSpy = vi.spyOn(apiClient, "submitReview");

      const inv = makeInvestigation();
      render(<ReviewFeedbackPanel investigation={inv} onUpdated={vi.fn()} />);

      fireEvent.click(screen.getByRole("button", { name: /Submit Feedback/i }));

      await waitFor(() => {
        expect(submitFeedbackSpy).toHaveBeenCalledTimes(1);
      });
      expect(submitReviewSpy).not.toHaveBeenCalled();
      expect(screen.getByText(/Non-mutating evaluation feedback saved/i)).toBeInTheDocument();
    });
  });
});
