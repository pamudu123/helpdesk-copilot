import { z } from "zod";

// Zod schemas for the frontend tools (CONTRACTS.md §9). They become the JSON schema the agent's
// model sees, so descriptions matter. Kept permissive (passthrough) so a minor shape drift from
// the agent still renders instead of failing argument parsing.

const cites = z.array(z.number().int()).describe("Indexes n into state.evidence (1-based)").default([]);

export const answerSchema = z
  .object({
    kind: z.enum(["case", "topic", "analytics", "similar", "draft"]),
    title: z.string(),
    summary: z
      .object({
        number: z.string(),
        priority: z.string(),
        state: z.string(),
        customer: z.string().optional(),
        product: z.string(),
        version: z.string(),
        sla: z.string().optional(),
        problem: z.string(),
        cites,
      })
      .optional(),
    timeline: z.array(z.object({ date: z.string(), event: z.string(), cites })).optional(),
    engineering: z
      .array(
        z.object({
          key: z.string(),
          title: z.string(),
          status: z.string(),
          fix_version: z.string().optional(),
          link: z.enum(["verified", "inferred", "candidate"]),
          link_id: z.number().int().optional(),
          cites,
        }),
      )
      .optional(),
    knowledge: z
      .array(
        z.object({
          id: z.string(),
          title: z.string(),
          applies_to: z.string().optional(),
          note: z.string().optional(),
          cites,
        }),
      )
      .optional(),
    similar: z
      .array(
        z.object({
          id: z.string().nullable().optional(),
          summary: z.string(),
          resolution: z.string().optional(),
          redacted: z.boolean(),
          similarity: z.number().optional(),
          cites,
        }),
      )
      .optional(),
    hypotheses: z
      .array(
        z.object({
          statement: z.string(),
          support: z.array(z.string()),
          against: z.array(z.string()),
          cites,
        }),
      )
      .optional(),
    next_steps: z.array(z.object({ action: z.string(), cites })).optional(),
    table: z
      .object({
        columns: z.array(z.string()),
        rows: z.array(z.array(z.union([z.string(), z.number()]))),
        note: z.string().optional(),
      })
      .optional(),
    chart: z
      .object({
        type: z.enum(["bar", "line"]),
        x: z.string(),
        series: z.array(z.object({ name: z.string(), values: z.array(z.number()) })),
        labels: z.array(z.string()),
      })
      .optional(),
    draft: z.object({ audience: z.string(), text: z.string() }).optional(),
    gaps: z.array(z.string()).describe("Always present; [] when nothing is missing"),
  })
  .passthrough();

export const showAnswerParams = z.object({
  answer: answerSchema.describe("The structured answer to render as cards"),
});

export const askScopeParams = z.object({
  question: z.string().describe("The clarifying question, e.g. 'For which scope?'"),
  fields: z
    .array(
      z.object({
        name: z.string(),
        label: z.string(),
        options: z.array(z.string()),
        default: z.string().optional(),
      }),
    )
    .describe("Dropdowns to show; the tool result is { [name]: chosen option }"),
});
