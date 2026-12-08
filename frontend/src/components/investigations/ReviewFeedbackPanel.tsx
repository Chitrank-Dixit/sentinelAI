"use client";

import { useState } from "react";
import { apiClient, ApiClientError } from "@/lib/api/client";
import type { InvestigationState } from "@/lib/validation/schemas";

const MAX_REVIEW_CYCLES = 3;

export function ReviewFeedbackPanel({
  investigation,
  onUpdated,
}: {
  investigation: InvestigationState;
  onUpdated: (next: InvestigationState) => void;
}) {
  const latestReport = investigation.report;
  const canReview =
    Boolean(latestReport) &&
    ["waiting_for_review", "completed", "inconclusive"].includes(investigation.status);
  const cyclesExhausted = investigation.review_cycles_used >= MAX_REVIEW_CYCLES;

  const [reviewer, setReviewer] = useState("sre-engineer");
  const [decision, setDecision] = useState<"accepted" | "rejected" | "needs_more_investigation">(
    "accepted"
  );
  const [comment, setComment] = useState("");
  const [submittingReview, setSubmittingReview] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [reviewSuccess, setReviewSuccess] = useState<string | null>(null);

  const [fbCategory, setFbCategory] = useState<
    | "incorrect_hypothesis"
    | "missing_evidence"
    | "incorrect_service_correlation"
    | "inaccurate_rca_explanation"
    | "useful_recommendation"
    | "general"
  >("general");
  const [fbRating, setFbRating] = useState<"positive" | "negative" | "neutral">("positive");
  const [fbComments, setFbComments] = useState("");
  const [submittingFeedback, setSubmittingFeedback] = useState(false);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const handleReviewSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!latestReport) return;
    setSubmittingReview(true);
    setReviewError(null);
    setReviewSuccess(null);
    try {
      const updated = await apiClient.submitReview(investigation.investigation_id, {
        reviewer: reviewer.trim() || "sre-engineer",
        decision,
        report_version: latestReport.version,
        comment,
        additional_questions:
          decision === "needs_more_investigation" && comment.trim() ? [comment.trim()] : [],
      });
      onUpdated(updated);
      setReviewSuccess(`Review (${decision}) recorded for report v${latestReport.version}.`);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 409) {
        setReviewError(`Conflict (409): ${err.message}`);
      } else {
        setReviewError(err instanceof Error ? err.message : "Failed to submit review");
      }
    } finally {
      setSubmittingReview(false);
    }
  };

  const handleFeedbackSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!latestReport) return;
    setSubmittingFeedback(true);
    setFeedbackMsg(null);
    try {
      await apiClient.submitFeedback(investigation.investigation_id, {
        report_id: latestReport.report_id,
        report_version: latestReport.version,
        category: fbCategory,
        rating: fbRating,
        comments: fbComments,
      });
      setFbComments("");
      setFeedbackMsg("Non-mutating evaluation feedback saved.");
    } catch (err) {
      setFeedbackMsg(err instanceof Error ? err.message : "Failed to save feedback");
    } finally {
      setSubmittingFeedback(false);
    }
  };

  if (!latestReport) {
    return (
      <p className="text-sm text-slate-400">
        Human review and feedback become available once an RCA report is generated.
      </p>
    );
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      <form
        onSubmit={(e) => void handleReviewSubmit(e)}
        className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 space-y-4"
      >
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-100">
            Human Review (Report v{latestReport.version})
          </h3>
          <span className="text-xs text-slate-400">
            Review cycles: {investigation.review_cycles_used} / {MAX_REVIEW_CYCLES}
          </span>
        </div>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Reviewer</span>
          <input
            type="text"
            required
            value={reviewer}
            onChange={(e) => setReviewer(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
          />
        </label>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Decision</span>
          <select
            value={decision}
            onChange={(e) =>
              setDecision(
                e.target.value as "accepted" | "rejected" | "needs_more_investigation"
              )
            }
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
          >
            <option value="accepted">Accept Conclusion</option>
            <option value="rejected">Reject Conclusion</option>
            <option value="needs_more_investigation" disabled={cyclesExhausted}>
              Request Additional Investigation{" "}
              {cyclesExhausted ? "(Max cycles reached)" : ""}
            </option>
          </select>
        </label>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Comments / Follow-up Questions</span>
          <textarea
            rows={3}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
          />
        </label>

        {reviewError ? (
          <p role="alert" className="text-xs text-rose-300">
            {reviewError}
          </p>
        ) : null}
        {reviewSuccess ? (
          <p role="status" className="text-xs text-emerald-300">
            {reviewSuccess}
          </p>
        ) : null}

        <button
          type="submit"
          disabled={!canReview || submittingReview}
          className="px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white disabled:opacity-50"
        >
          {submittingReview ? "Submitting..." : "Submit Review"}
        </button>
      </form>

      <form
        onSubmit={(e) => void handleFeedbackSubmit(e)}
        className="p-4 rounded-lg border border-slate-800 bg-slate-900/60 space-y-4"
      >
        <h3 className="text-sm font-semibold text-slate-100">
          Report Evaluation Feedback (Non-Mutating)
        </h3>

        <div className="grid grid-cols-2 gap-3">
          <label className="block text-xs text-slate-300 space-y-1">
            <span>Category</span>
            <select
              value={fbCategory}
              onChange={(e) => setFbCategory(e.target.value as typeof fbCategory)}
              className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="general">General</option>
              <option value="incorrect_hypothesis">Incorrect Hypothesis</option>
              <option value="missing_evidence">Missing Evidence</option>
              <option value="incorrect_service_correlation">Incorrect Service Correlation</option>
              <option value="inaccurate_rca_explanation">Inaccurate RCA Explanation</option>
              <option value="useful_recommendation">Useful Recommendation</option>
            </select>
          </label>
          <label className="block text-xs text-slate-300 space-y-1">
            <span>Rating</span>
            <select
              value={fbRating}
              onChange={(e) => setFbRating(e.target.value as typeof fbRating)}
              className="w-full rounded bg-slate-950 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="positive">Positive</option>
              <option value="neutral">Neutral</option>
              <option value="negative">Negative</option>
            </select>
          </label>
        </div>

        <label className="block text-xs text-slate-300 space-y-1">
          <span>Feedback Notes</span>
          <textarea
            rows={3}
            value={fbComments}
            onChange={(e) => setFbComments(e.target.value)}
            className="w-full rounded bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-slate-100"
          />
        </label>

        {feedbackMsg ? <p className="text-xs text-sky-300">{feedbackMsg}</p> : null}

        <button
          type="submit"
          disabled={submittingFeedback}
          className="px-4 py-2 rounded bg-slate-700 hover:bg-slate-600 text-xs font-semibold text-white disabled:opacity-50"
        >
          {submittingFeedback ? "Saving..." : "Submit Feedback"}
        </button>
      </form>
    </div>
  );
}
