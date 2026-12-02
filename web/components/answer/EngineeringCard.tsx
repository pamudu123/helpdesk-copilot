"use client";

import { useState } from "react";
import type { Answer } from "@/lib/types";
import { Cites } from "../citations";
import { Badge, Card, Empty } from "./Card";

type Item = NonNullable<Answer["engineering"]>[number];
type Review = "idle" | "saving" | "confirmed" | "rejected" | "error";

export function LinkBadge({ link }: { link: Item["link"] | "none" }) {
  if (link === "none") return <Badge tone="slate">no link</Badge>;
  if (link === "verified") return <Badge tone="green">verified link</Badge>;
  if (link === "inferred") return <Badge tone="amber">inferred link</Badge>;
  return <Badge tone="slate">candidate link</Badge>;
}

export type ReviewFn = (linkId: number, decision: "confirmed" | "rejected") => Promise<void>;

/** Default review: POST to the Next.js route, which adds the user's bearer. */
export const postReview: ReviewFn = async (linkId, decision) => {
  const res = await fetch(`/api/links/${linkId}/review`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body?.error?.message ?? `Review failed (${res.status})`);
  }
};

export function ReviewButtons({ linkId, onReview = postReview }: { linkId: number; onReview?: ReviewFn }) {
  const [state, setState] = useState<Review>("idle");
  const [msg, setMsg] = useState<string | null>(null);

  async function review(decision: "confirmed" | "rejected") {
    setState("saving");
    setMsg(null);
    try {
      await onReview(linkId, decision);
      setState(decision);
    } catch (e) {
      setState("error");
      setMsg(e instanceof Error ? e.message : "Review failed");
    }
  }

  if (state === "confirmed") return <Badge tone="green">you confirmed this link</Badge>;
  if (state === "rejected") return <Badge tone="red">you rejected this link</Badge>;
  return (
    <span className="inline-flex items-center gap-1">
      <button
        type="button"
        className="btn-xs"
        disabled={state === "saving"}
        onClick={() => review("confirmed")}
      >
        Confirm
      </button>
      <button
        type="button"
        className="btn-xs"
        disabled={state === "saving"}
        onClick={() => review("rejected")}
      >
        Reject
      </button>
      {msg && <span className="text-xs text-red-600">{msg}</span>}
    </span>
  );
}

export function EngineeringCard({ items }: { items: Item[] }) {
  return (
    <Card title="Engineering" testId="card-engineering">
      {items.length === 0 ? (
        <Empty>No linked engineering issues found.</Empty>
      ) : (
        <ul className="space-y-2">
          {items.map((it) => (
            <li key={it.key} className="flex flex-col gap-1">
              <div>
                <a className="font-medium text-blue-700 hover:underline" href={`/records/jira/${encodeURIComponent(it.key)}`} target="_blank" rel="noopener noreferrer">
                  {it.key}
                </a>{" "}
                <span>{it.title}</span>
                <Cites cites={it.cites} />
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                <LinkBadge link={it.link} />
                <span>{it.status}</span>
                {it.fix_version && <span>· fix in {it.fix_version}</span>}
                {typeof it.link_id === "number" && <ReviewButtons linkId={it.link_id} />}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
