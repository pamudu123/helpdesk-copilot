import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AnswerFeedback } from "@/components/AnswerFeedback";
import { TurnReply, TurnsContext, userQuestions } from "@/components/ChatTurns";
import { parseFeedback, type Feedback } from "@/lib/feedback";

// --- server-side mocks for the API route --------------------------------------------------------
const session = vi.hoisted(() => ({ bearer: null as string | null }));
vi.mock("@/lib/auth/session", () => ({ getBearer: async () => session.bearer }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("parseFeedback", () => {
  const base = { thread_id: "t1", user_message_id: "u1", rating: "down" };

  it("rejects bad bodies", () => {
    expect(parseFeedback(null)).toEqual({ ok: false, error: "expected a JSON object" });
    expect(parseFeedback({ ...base, rating: "meh" }).ok).toBe(false);
    expect(parseFeedback({ ...base, thread_id: " " }).ok).toBe(false);
    expect(parseFeedback({ ...base, reasons: ["rude"] }).ok).toBe(false);
    expect(parseFeedback({ ...base, route: "slow" }).ok).toBe(false);
    expect(parseFeedback({ ...base, duration_ms: -5 }).ok).toBe(false);
    expect(parseFeedback({ ...base, comment: 7 }).ok).toBe(false);
  });

  it("normalises reasons, comment and question", () => {
    const r = parseFeedback({ ...base, reasons: ["other", "wrong_facts", "other"], comment: "  meh  ", question: "q".repeat(900), duration_ms: 812.6 });
    expect(r.ok && r.value).toMatchObject({ reasons: ["wrong_facts", "other"], comment: "meh", duration_ms: 813, route: null });
    expect(r.ok && r.value.question?.length).toBe(500);
    const up = parseFeedback({ ...base, rating: "up", reasons: ["wrong_facts"], comment: "x" });
    expect(up.ok && up.value).toMatchObject({ rating: "up", reasons: [], comment: null });
  });
});

describe("POST /api/feedback", () => {
  const post = async (body: unknown) => {
    const { POST } = await import("@/app/api/feedback/route");
    return POST(new Request("http://localhost/api/feedback", { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) }));
  };
  const valid = { thread_id: "t1", user_message_id: "u1", rating: "up", route: "quick", duration_ms: 4000 };
  let upstream: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    session.bearer = "Bearer tok-alice";
    upstream = vi.fn(async () => new Response(JSON.stringify({ id: 1, rating: "up" }), { status: 200 }));
    vi.stubGlobal("fetch", upstream);
  });

  it("needs a signed-in user", async () => {
    session.bearer = null;
    const res = await post(valid);
    expect(res.status).toBe(401);
    expect(upstream).not.toHaveBeenCalled();
  });

  it("validates the body before calling sources", async () => {
    expect((await post("not json")).status).toBe(400);
    const res = await post({ ...valid, rating: "sideways" });
    expect(res.status).toBe(400);
    expect((await res.json()).error.code).toBe("bad_request");
    expect(upstream).not.toHaveBeenCalled();
  });

  it("forwards clean feedback with the user's bearer", async () => {
    const res = await post({ ...valid, user_id: "someone-else", extra: 1 });
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ id: 1, rating: "up" });
    const [url, init] = upstream.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/feedback$/);
    expect(new Headers(init.headers).get("Authorization")).toBe("Bearer tok-alice");
    const sent = JSON.parse(String(init.body));
    expect(sent).not.toHaveProperty("user_id"); // the user comes from the token, never the body
    expect(sent).toMatchObject({ thread_id: "t1", user_message_id: "u1", rating: "up", reasons: [], route: "quick" });
  });

  it("reports sources being down", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("ECONNREFUSED"); }));
    expect((await post(valid)).status).toBe(502);
  });
});

describe("thumbs flow", () => {
  const props = { threadId: "t1", userMessageId: "u1", question: "hi", route: "quick" as const, durationMs: 4200 };

  it("thumbs up stores a rating; thumbs down opens the reasons form; rating can change", async () => {
    const sent: Feedback[] = [];
    const send = vi.fn(async (f: Feedback) => void sent.push(f));
    render(<AnswerFeedback {...props} send={send} />);

    fireEvent.click(screen.getByRole("button", { name: "Good answer" }));
    await screen.findByText("Thanks for the feedback");
    expect(sent[0]).toEqual({ thread_id: "t1", user_message_id: "u1", question: "hi", rating: "up", reasons: [], comment: null, route: "quick", duration_ms: 4200 });
    expect(screen.getByRole("button", { name: "Good answer" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByTestId("feedback-form")).toBeNull();

    // change to thumbs down: stored at once, form asks why
    fireEvent.click(screen.getByRole("button", { name: "Bad answer" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]).toMatchObject({ rating: "down", reasons: [], comment: null });
    expect(screen.getByRole("button", { name: "Good answer" }).getAttribute("aria-pressed")).toBe("false");
    const form = screen.getByTestId("feedback-form");
    for (const label of ["Wrong facts", "Missing information", "Wrong citation", "Too slow", "Not useful", "Other"]) {
      expect(screen.getByLabelText(label)).toBeTruthy();
    }
    fireEvent.click(screen.getByLabelText("Wrong citation"));
    fireEvent.click(screen.getByLabelText("Too slow"));
    fireEvent.click(screen.getByLabelText("Too slow")); // unticked again
    fireEvent.change(screen.getByLabelText("Comment (optional)"), { target: { value: "  [2] is the wrong doc " } });
    await act(async () => void fireEvent.submit(form));
    expect(sent[2]).toMatchObject({ rating: "down", reasons: ["wrong_citation"], comment: "[2] is the wrong doc" });
    expect(screen.queryByTestId("feedback-form")).toBeNull();
    expect(screen.getByText("Thanks for the feedback")).toBeTruthy();
    expect(send).toHaveBeenCalledTimes(3);
  });

  it("does not show an error when the rating is not saved (MVP)", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    render(<AnswerFeedback {...props} send={async () => Promise.reject(new Error("502"))} />);
    fireEvent.click(screen.getByRole("button", { name: "Good answer" }));
    await screen.findByText("Thanks for the feedback");
    expect(screen.queryByText(/not saved|try again/i)).toBeNull();
    warn.mockRestore();
  });

  it("appears in the turn footer only once the answer is finished, and survives a remount", async () => {
    let kept: unknown;
    const ui = (end?: number, isRunning = false) => (
      <TurnsContext.Provider
        value={{ timings: { u1: { start: 0, end, mode: "quick" } }, latestUserId: "u1", isRunning, threadId: "t1", questions: { u1: "hi" } }}
      >
        <TurnReply groupKey="reply:u1" messages={[]} state={kept} setState={(s) => (kept = s)}>
          <p>answer</p>
        </TurnReply>
      </TurnsContext.Provider>
    );
    const { rerender } = render(ui(undefined, true));
    expect(screen.getByTestId("answer-time").textContent).toMatch(/^Working/);
    expect(screen.queryByTestId("answer-feedback")).toBeNull();
    rerender(ui(4200));
    expect(screen.getByTestId("answer-time").textContent).toBe("Answered in 4.2s · quick answer");
    expect(screen.getByTestId("answer-feedback")).toBeTruthy();

    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    fireEvent.click(screen.getByRole("button", { name: "Good answer" }));
    await screen.findByText("Thanks for the feedback");
    expect(kept).toEqual({ feedback: { rating: "up", reasons: [], comment: "" } });
    cleanup(); // the virtualised list unmounts the row; the view keeps the group state
    render(ui(4200));
    expect(screen.getByRole("button", { name: "Good answer" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("collects question text per user message", () => {
    expect(
      userQuestions([
        { id: "u1", role: "user", content: "hi" },
        { id: "a1", role: "assistant", content: "hello" },
        { id: "u2", role: "user", content: [{ type: "text", text: "CS0012345" }] },
      ] as never),
    ).toEqual({ u1: "hi", u2: "CS0012345" });
  });
});
