// Answer feedback (CONTRACTS.md §9b): shared by the thumbs UI and POST /api/feedback.

export const FEEDBACK_REASONS = [
  { id: "wrong_facts", label: "Wrong facts" },
  { id: "missing_information", label: "Missing information" },
  { id: "wrong_citation", label: "Wrong citation" },
  { id: "too_slow", label: "Too slow" },
  { id: "not_useful", label: "Not useful" },
  { id: "other", label: "Other" },
] as const;

export type FeedbackReason = (typeof FEEDBACK_REASONS)[number]["id"];
export type FeedbackRating = "up" | "down";

export type Feedback = {
  thread_id: string;
  user_message_id: string;
  question?: string | null;
  rating: FeedbackRating;
  reasons: FeedbackReason[];
  comment?: string | null;
  route?: "quick" | "deep" | null;
  duration_ms?: number | null;
};

export const QUESTION_MAX = 500;
export const COMMENT_MAX = 2000;
const REASON_IDS: readonly string[] = FEEDBACK_REASONS.map((r) => r.id);

function ident(v: unknown): string | null {
  return typeof v === "string" && v.trim().length > 0 && v.trim().length <= 200 ? v.trim() : null;
}

/** Validates and normalises a request body. Returns the clean feedback or an error message. */
export function parseFeedback(body: unknown): { ok: true; value: Feedback } | { ok: false; error: string } {
  if (!body || typeof body !== "object" || Array.isArray(body)) return { ok: false, error: "expected a JSON object" };
  const b = body as Record<string, unknown>;
  const thread_id = ident(b.thread_id);
  const user_message_id = ident(b.user_message_id);
  if (!thread_id || !user_message_id) return { ok: false, error: "thread_id and user_message_id are required" };
  if (b.rating !== "up" && b.rating !== "down") return { ok: false, error: "rating must be 'up' or 'down'" };
  const rating = b.rating;
  const rawReasons = b.reasons ?? [];
  if (!Array.isArray(rawReasons) || rawReasons.some((r) => typeof r !== "string" || !REASON_IDS.includes(r))) {
    return { ok: false, error: `reasons must be a list of ${REASON_IDS.join(", ")}` };
  }
  if (b.comment != null && typeof b.comment !== "string") return { ok: false, error: "comment must be a string" };
  if (b.route != null && b.route !== "quick" && b.route !== "deep") return { ok: false, error: "route must be 'quick' or 'deep'" };
  const d = b.duration_ms;
  if (d != null && (typeof d !== "number" || !Number.isFinite(d) || d < 0)) {
    return { ok: false, error: "duration_ms must be a non-negative number" };
  }
  const reasons = rating === "up" ? [] : REASON_IDS.filter((id) => rawReasons.includes(id)) as FeedbackReason[];
  const comment = rating === "up" ? null : (typeof b.comment === "string" ? b.comment.trim().slice(0, COMMENT_MAX) : "") || null;
  const question = typeof b.question === "string" ? b.question.trim().slice(0, QUESTION_MAX) || null : null;
  return {
    ok: true,
    value: {
      thread_id,
      user_message_id,
      question,
      rating,
      reasons,
      comment,
      route: (b.route as "quick" | "deep" | null | undefined) ?? null,
      duration_ms: d == null ? null : Math.round(d as number),
    },
  };
}

/** Browser-side: store a rating. Throws on failure so the UI can show it. */
export async function sendFeedback(feedback: Feedback, fetchImpl: typeof fetch = fetch): Promise<void> {
  const res = await fetchImpl("/api/feedback", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(feedback),
  });
  if (!res.ok) throw new Error(`feedback not saved (${res.status})`);
}
