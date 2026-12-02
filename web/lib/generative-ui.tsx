"use client";

// A2UI catalogue for Case Intelligence (CONTRACTS.md §11). The descriptions below go to the model
// verbatim in the "Generative UI guide" context entry, so they say when to use each component.

import { createGenerativeUI, standardUI, type GenerativeUIComponentProps } from "@copilotkit/react-core/v2/generative-ui";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import { z } from "zod";
import {
  CaseSummaryCard,
  GapsCard,
  Hypotheses,
  KnowledgeCard,
  NextSteps as NextStepsCard,
  SimilarCases as SimilarCasesCard,
  TimelineCard,
} from "@/components/answer/AnswerView";
import { Card } from "@/components/answer/Card";
import { DraftCard } from "@/components/answer/DraftCard";
import { LinkBadge, postReview, ReviewButtons, type ReviewFn } from "@/components/answer/EngineeringCard";
import { Cites, CitedText, evidenceHref, useEvidence } from "@/components/citations";
import type { Evidence } from "@/lib/types";

const cites = z.array(z.number().int()).describe("Evidence numbers n backing this item (state.evidence[n-1])").default([]);

// ---------- schemas (exported for tests and the dev preview) ----------

export const caseSummaryProps = z.object({
  number: z.string().describe("Case number, e.g. CS0012345"),
  priority: z.string().describe("P1-P4"),
  state: z.string(),
  customer: z.string().optional(),
  product: z.string(),
  version: z.string(),
  sla: z.string().optional().describe("SLA position, e.g. '3h left' or 'breached'"),
  problem: z.string().describe("One-line problem statement from the live case record"),
  cites,
});

export const timelineProps = z.object({
  items: z.array(z.object({ date: z.string().describe("YYYY-MM-DD"), event: z.string(), cites })),
});

export const issueCardProps = z.object({
  key: z.string().describe("Jira key, e.g. PORT-4821"),
  title: z.string(),
  status: z.string(),
  fix_version: z.string().optional(),
  release_date: z.string().optional().describe("Release date of the fix version, YYYY-MM-DD"),
  link: z
    .enum(["verified", "inferred", "candidate", "none"])
    .describe("verified = explicit reference in the record; inferred/candidate = matched; none = no link to the case"),
  link_id: z.number().int().optional().describe("Link id from get_links / evidence (enables Confirm/Reject)"),
  cites,
  // React swallows a prop named "key", so the renderer copies it here (bound: the model never sees it).
  jira_key: z.string().optional(),
});

export const documentCardProps = z.object({
  doc_id: z.string().describe("SharePoint document id, e.g. DOC-0042"),
  title: z.string(),
  applies_to: z.string().optional().describe("Product/version scope the guidance applies to, e.g. 'Portal 8.x'"),
  note: z.string().optional().describe("What in the document is relevant (section, workaround)"),
  cites,
});

export const similarCasesProps = z.object({
  items: z.array(
    z.object({
      id: z.string().nullable().optional().describe("Case number; omit for redacted items"),
      summary: z.string(),
      resolution: z.string().optional(),
      redacted: z.boolean().describe("true = another customer's case: technical resolution only, no id"),
      similarity: z.number().optional(),
      cites,
    }),
  ),
});

export const hypothesisProps = z.object({
  statement: z.string(),
  support: z.array(z.string()).describe("Evidence for, each may cite [n]"),
  against: z.array(z.string()).describe("Evidence against or not yet confirmed"),
  cites,
});

export const nextStepsProps = z.object({
  items: z.array(z.object({ action: z.string(), cites })),
});

export const gapsProps = z.object({
  items: z.array(z.string()).describe("Sources not reached, access denied, truncation, removed citations. [] = no gaps"),
});

export const draftNoteProps = z.object({
  audience: z.string().describe("e.g. L3, customer, team lead"),
  text: z.string().describe("Plain-text draft; the user edits and copies it, nothing is sent"),
});

export const reviewLinkParams = z.object({
  link_id: z.number().int(),
  decision: z.enum(["confirmed", "rejected"]),
});

// ---------- citation-aware markdown (Text / Markdown overrides) ----------

const CITE_RE = /\[(\d{1,3})\](?!\()/g;

/** Turns inline [n] into markdown links to the evidence record; unknown n stay plain text. */
export function linkCitations(text: string, evidence: Evidence[]): string {
  return text.replace(CITE_RE, (whole, num: string) => {
    const n = Number(num);
    const href = evidenceHref(evidence.find((e) => e.n === n) ?? evidence[n - 1]);
    return href ? `[\\[${n}\\]](${href} "cite:${n}")` : `\\[${n}\\]`;
  });
}

const mdComponents = (inline: boolean): Components => ({
  a: ({ href, title, children }) => {
    const isCite = typeof title === "string" && title.startsWith("cite:");
    if (isCite) {
      return (
        <a className="cite" href={href} target="_blank" rel="noopener noreferrer" data-cite={title.slice(5)}>
          {children}
        </a>
      );
    }
    const internal = typeof href === "string" && href.startsWith("/");
    return (
      <a className="text-blue-700 hover:underline" href={href} {...(internal ? {} : { target: "_blank", rel: "noopener noreferrer" })}>
        {children}
      </a>
    );
  },
  ...(inline ? { p: ({ children }) => <>{children}</> } : {}),
});

export function CitedMarkdown({ text, inline = false }: { text: string; inline?: boolean }) {
  const evidence = useEvidence();
  return (
    <ReactMarkdown remarkPlugins={[remarkGfm]} components={mdComponents(inline)}>
      {linkCitations(text, evidence)}
    </ReactMarkdown>
  );
}

const TEXT_SIZE: Record<string, string> = {
  "3xs": "text-[10px]",
  "2xs": "text-[11px]",
  xs: "text-xs",
  sm: "text-sm",
  md: "text-sm",
  lg: "text-base",
};
const WEIGHT: Record<string, string> = { normal: "font-normal", medium: "font-medium", semibold: "font-semibold", bold: "font-bold" };

type TextProps = GenerativeUIComponentProps<typeof caseStandardUI, "Text">;
type MarkdownProps = GenerativeUIComponentProps<typeof caseStandardUI, "Markdown">;

function CitedTextOverride(props: TextProps) {
  const p = props as unknown as { text?: string | number; size?: string; weight?: string; strong?: boolean; inline?: boolean; preserveWhitespace?: boolean };
  if (p.text === undefined || p.text === null || p.text === "") return null;
  const cls = [
    "ci-a2ui-text text-slate-800",
    TEXT_SIZE[p.size ?? "md"] ?? "text-sm",
    p.strong ? "font-semibold" : WEIGHT[p.weight ?? ""] ?? "",
    p.preserveWhitespace ? "whitespace-pre-wrap" : "",
  ].join(" ");
  const Tag = p.inline ? "span" : "div";
  return (
    <Tag className={cls}>
      <CitedMarkdown text={String(p.text)} inline />
    </Tag>
  );
}

function CitedMarkdownOverride(props: MarkdownProps) {
  const p = props as unknown as { text?: string };
  if (!p.text) return null;
  return (
    <div className="doc-markdown ci-a2ui-markdown text-sm text-slate-800">
      <CitedMarkdown text={p.text} />
    </div>
  );
}

// ---------- custom components ----------

type Props<S extends z.ZodTypeAny> = z.infer<S>;

function CaseSummary(p: Props<typeof caseSummaryProps>) {
  return <CaseSummaryCard s={{ ...p, cites: p.cites ?? [] }} />;
}

function Timeline(p: Props<typeof timelineProps>) {
  return <TimelineCard items={(p.items ?? []).map((i) => ({ ...i, cites: i.cites ?? [] }))} />;
}

function IssueCard(p: Omit<Props<typeof issueCardProps>, "key"> & { key?: string } & { onReviewLink?: (args: z.infer<typeof reviewLinkParams>) => Promise<{ ok: boolean; error?: unknown }> }) {
  const review: ReviewFn = p.onReviewLink
    ? async (link_id, decision) => {
        const r = await p.onReviewLink!({ link_id, decision });
        if (!r.ok) throw new Error("Review failed");
      }
    : postReview;
  const issueKey = p.jira_key ?? "";
  const canReview = typeof p.link_id === "number" && (p.link === "inferred" || p.link === "candidate");
  return (
    <Card title="Engineering" testId="a2ui-issue">
      <div>
        <a className="font-medium text-blue-700 hover:underline" href={`/records/jira/${encodeURIComponent(issueKey)}`} target="_blank" rel="noopener noreferrer">
          {issueKey}
        </a>{" "}
        <span>
          <CitedText text={p.title} />
        </span>
        <Cites cites={p.cites} />
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
        <LinkBadge link={p.link} />
        <span>{p.status}</span>
        {p.fix_version && <span>· fix in {p.fix_version}</span>}
        {p.release_date && <span>· release {p.release_date}</span>}
        {canReview && <ReviewButtons linkId={p.link_id!} onReview={review} />}
      </div>
    </Card>
  );
}

function DocumentCard(p: Props<typeof documentCardProps>) {
  return <KnowledgeCard items={[{ id: p.doc_id, title: p.title, applies_to: p.applies_to, note: p.note, cites: p.cites ?? [] }]} />;
}

function SimilarCases(p: Props<typeof similarCasesProps>) {
  // A redacted item never links, even if an id slipped through.
  const items = (p.items ?? []).map((i) => ({ ...i, id: i.redacted ? undefined : i.id, cites: i.cites ?? [] }));
  return <SimilarCasesCard items={items} />;
}

function Hypothesis(p: Props<typeof hypothesisProps>) {
  return <Hypotheses items={[{ statement: p.statement, support: p.support ?? [], against: p.against ?? [], cites: p.cites ?? [] }]} />;
}

function NextSteps(p: Props<typeof nextStepsProps>) {
  return <NextStepsCard items={(p.items ?? []).map((i) => ({ ...i, cites: i.cites ?? [] }))} />;
}

function Gaps(p: Props<typeof gapsProps>) {
  return <GapsCard gaps={p.items ?? []} />;
}

function DraftNote(p: Props<typeof draftNoteProps>) {
  return <DraftCard draft={{ audience: p.audience, text: p.text }} />;
}

export const CUSTOM_COMPONENTS = [
  "CaseSummary",
  "Timeline",
  "IssueCard",
  "DocumentCard",
  "SimilarCases",
  "Hypothesis",
  "NextSteps",
  "Gaps",
  "DraftNote",
] as const;

/** Standard components the agent may use (CONTRACTS §11). The rest are omitted to keep the guide small. */
export const STANDARD_KEPT = ["Card", "Column", "Row", "Title", "Text", "Markdown", "Badge", "Table", "Chart", "Divider", "Form", "Select", "Button", "FollowUp"] as const;
const ALL_STANDARD = [
  "Box", "Column", "Row", "Grid", "GridItem", "Card", "Flow", "FlowItem", "Carousel", "CarouselItem", "CarouselMediaItem", "Spacer", "Divider", "Tabs",
  "Title", "Text", "Caption", "Label", "Bold", "Italic", "Underline", "Strikethrough", "Badge", "Blockquote", "Code", "Markdown", "Math", "ShimmerText",
  "Link", "Tooltip", "Button", "Pressable", "Form", "TextField", "TextArea", "Select", "CheckBox", "Radio", "RadioGroup", "Slider", "SegmentedControl",
  "ChoicePicker", "DateTimeInput", "PulseIndicator", "FlashcardFlip", "Popover", "PopoverTrigger", "PopoverContent", "Modal", "Table", "TableSection",
  "TableRow", "TableCell", "List", "ListItem", "Chart", "Map", "Image", "Icon", "Favicon", "Svg", "Video", "AudioPlayer", "HtmlView", "LinkCard",
  "Citation", "FollowUp", "EntityCard", "ImageGrid",
] as const;
type StandardName = (typeof ALL_STANDARD)[number];
const OMITTED = ALL_STANDARD.filter((n) => !(STANDARD_KEPT as readonly string[]).includes(n)) as Exclude<StandardName, (typeof STANDARD_KEPT)[number]>[];
const caseStandardUI = standardUI.omit(OMITTED);

export const caseUI = createGenerativeUI({
  id: "case-intel",
  extends: [caseStandardUI],
  functions: {
    reviewLink: {
      description: "Records the user's Confirm/Reject of a cross-system link. Called by IssueCard buttons only.",
      parameters: reviewLinkParams,
    },
  },
  overrides: {
    Text: { component: CitedTextOverride },
    Markdown: { component: CitedMarkdownOverride },
  },
  components: {
    CaseSummary: {
      component: CaseSummary,
      description:
        "Header card of a case answer: number, priority, state, customer, product+version, SLA position and the one-line problem. Use first in every answer about a case ID. Facts from the live case record only.",
      props: caseSummaryProps,
    },
    Timeline: {
      component: Timeline,
      description: "Dated events of a case (opened, comments, work notes, status changes), oldest first, each line cited. Use in case answers.",
      props: timelineProps,
    },
    IssueCard: {
      component: IssueCard,
      description:
        "One Jira issue linked to the case or topic: key, title, status, fix version and release date, and the link label (verified = explicit reference, inferred/candidate = matched, none). One IssueCard per issue. Also use alone to answer a follow-up about one issue (e.g. when a fix ships).",
      props: issueCardProps,
      bind: { jira_key: (_state: Record<string, unknown>, props: Record<string, unknown>) => (typeof props.key === "string" ? props.key : undefined) },
      events: { onReviewLink: { description: "Confirm/Reject buttons (wired by the app)." } },
    },
    DocumentCard: {
      component: DocumentCard,
      description: "One SharePoint document (runbook, release note, design) that applies, with the version scope and what part is relevant. One per document.",
      props: documentCardProps,
    },
    SimilarCases: {
      component: SimilarCases,
      description:
        "Past or open cases with the same problem and the resolution used. Items with redacted: true are other customers' cases: give summary and resolution only, never an id.",
      props: similarCasesProps,
    },
    Hypothesis: {
      component: Hypothesis,
      description: "A likely cause, always shown labelled as a hypothesis, with supporting and conflicting evidence. One per hypothesis.",
      props: hypothesisProps,
    },
    NextSteps: {
      component: NextSteps,
      description: "Numbered concrete actions for the engineer, each tied to evidence.",
      props: nextStepsProps,
    },
    Gaps: {
      component: Gaps,
      description:
        "What is missing: sources that did not answer, records the user cannot access, truncated results, removed citations. Required in every answer; items: [] shows 'No gaps'.",
      props: gapsProps,
    },
    DraftNote: {
      component: DraftNote,
      description: "An editable draft (escalation note, customer update) the user copies. Nothing is sent or written anywhere. Use for draft/escalation requests.",
      props: draftNoteProps,
    },
  },
});

