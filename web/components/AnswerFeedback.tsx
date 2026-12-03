"use client";

import { useState } from "react";
import { FEEDBACK_REASONS, sendFeedback, type Feedback, type FeedbackReason, type FeedbackRating } from "@/lib/feedback";

// Thumbs up / down under a finished answer (CONTRACTS.md §9b). One rating per answer; clicking
// again changes it. Thumbs down is stored at once, then a small form asks why (optional).

export type AnswerFeedbackProps = {
  threadId: string;
  userMessageId: string;
  question?: string;
  route?: "quick" | "deep";
  durationMs?: number;
  send?: (f: Feedback) => Promise<void>;
  /** Last saved rating, kept by the chat view so it survives the row remounting. */
  saved?: SavedFeedback;
  onSaved?: (s: SavedFeedback) => void;
};

export type SavedFeedback = { rating: FeedbackRating; reasons: FeedbackReason[]; comment: string };

type Status = "idle" | "saving" | "saved"; // a failed save is shown as saved (MVP; logged to the console)

export function AnswerFeedback({
  threadId,
  userMessageId,
  question,
  route,
  durationMs,
  send = sendFeedback,
  saved,
  onSaved,
}: AnswerFeedbackProps) {
  const [rating, setRating] = useState<FeedbackRating | null>(saved?.rating ?? null);
  const [formOpen, setFormOpen] = useState(false);
  const [reasons, setReasons] = useState<FeedbackReason[]>(saved?.reasons ?? []);
  const [comment, setComment] = useState(saved?.comment ?? "");
  const [status, setStatus] = useState<Status>("idle");

  const save = async (r: FeedbackRating, why: FeedbackReason[] = [], note = "") => {
    setStatus("saving");
    try {
      await send({
        thread_id: threadId,
        user_message_id: userMessageId,
        question: question ?? null,
        rating: r,
        reasons: why,
        comment: note.trim() || null,
        route: route ?? null,
        duration_ms: durationMs ?? null,
      });
      setStatus("saved");
      onSaved?.({ rating: r, reasons: why, comment: note });
    } catch (err) {
      // MVP: a rating that could not be stored is not worth interrupting the user for.
      console.warn("feedback not saved", err);
      setStatus("saved");
      onSaved?.({ rating: r, reasons: why, comment: note });
    }
  };

  const rate = (r: FeedbackRating) => {
    setRating(r);
    setFormOpen(r === "down");
    if (r === "up") {
      setReasons([]);
      setComment("");
    }
    void save(r, r === "down" ? reasons : [], r === "down" ? comment : "");
  };

  const toggleReason = (id: FeedbackReason) =>
    setReasons((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));

  const submitReasons = async (e: React.FormEvent) => {
    e.preventDefault();
    await save("down", reasons, comment);
    setFormOpen(false);
  };

  const btn = (r: FeedbackRating, label: string, icon: string) => (
    <button
      type="button"
      className={`ci-feedback-btn${rating === r ? " ci-feedback-btn-on" : ""}`}
      aria-label={label}
      aria-pressed={rating === r}
      title={label}
      onClick={() => rate(r)}
      data-testid={`feedback-${r}`}
    >
      {icon}
    </button>
  );

  return (
    <div className="ci-feedback" data-testid="answer-feedback">
      {btn("up", "Good answer", "👍")}
      {btn("down", "Bad answer", "👎")}
      <span className="ci-feedback-status" role="status" aria-live="polite">
        {status === "saving" ? "Saving…" : status === "saved" && !formOpen ? "Thanks for the feedback" : ""}
      </span>
      {formOpen && (
        <form className="ci-feedback-form" onSubmit={submitReasons} data-testid="feedback-form" aria-label="What was wrong?">
          <fieldset>
            <legend>What was wrong?</legend>
            {FEEDBACK_REASONS.map((r) => (
              <label key={r.id}>
                <input type="checkbox" checked={reasons.includes(r.id)} onChange={() => toggleReason(r.id)} /> {r.label}
              </label>
            ))}
          </fieldset>
          <textarea
            aria-label="Comment (optional)"
            placeholder="Comment (optional)"
            maxLength={2000}
            rows={2}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <span className="ci-feedback-actions">
            <button type="submit" disabled={status === "saving"}>Send</button>
            <button type="button" onClick={() => setFormOpen(false)}>Close</button>
          </span>
        </form>
      )}
    </div>
  );
}
