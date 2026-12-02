# A2UI `render_ui`: notes for the agent builder

This file records what the installed packages do (`@copilotkit/runtime` 1.90.2, `@copilotkit/shared` 1.90.2), read from their source. CONTRACTS.md §11 is the contract. This file adds the wire details.

## 1. Who adds the tool

The web provider sends the catalog envelope in `forwardedProps.copilotkit.ui` on every run (tool transport). For agent `case_intel`, the runtime route (`web/app/api/copilotkit/[[...slug]]/route.ts`) turns on `generativeUI`. The runtime middleware (`GenerativeUIMiddleware`, `runtime/dist/v2/runtime/generative-ui/generative-ui-middleware.mjs`) then does three things on each run, **before** the request reaches the agent:

- it appends the tool `render_ui` to `RunAgentInput.tools`, replacing any tool with the same name;
- it appends a context entry with description
  `"Generative UI guide: available components, functions, targets, and how to call render_ui."`.
  Its `value` is the full guide: the rules, the targets, every component with its props/events/slots, the functions, and the existing surfaces;
- it watches the agent's output stream for `TOOL_CALL_START/ARGS/END` with `toolCallName == "render_ui"`. It validates each complete operation against the catalog and turns it into `ACTIVITY_SNAPSHOT`/`ACTIVITY_DELTA` events that the client renders.

The agent must pass the `render_ui` tool and that context entry to the model **unchanged** (CopilotKitMiddleware already forwards tools and context).

## 2. Tool definition (exact, as the runtime injects it)

```json
{
  "name": "render_ui",
  "description": "Render or update generative UI surfaces, or call app functions, with A2UI v1.0 operations. Follow the generative UI guide in context.",
  "parameters": {
    "type": "object",
    "properties": {
      "target": {
        "type": "string",
        "enum": ["chat"],
        "description": "Where the surface is shown: \"chat\" or a named inline target."
      },
      "operations": {
        "type": "array",
        "description": "A2UI v1.0 operations, applied in order.",
        "items": { "type": "object" }
      }
    },
    "required": ["target", "operations"]
  }
}
```

The web app mounts no named targets, so `target` is always `"chat"`.

## 3. Operations

Every operation has `"version":"1.0"` and exactly one of these keys:

- `createSurface`: `{"surfaceId":"<new id>","dataModel":{...}?,"components":[...]?}`. This is the first operation of a surface. The surface renders from the component with `"id":"root"`.
- `updateComponents`: `{"surfaceId":"<id>","components":[...]}`. Adds or replaces components by id. An update replaces **all** props of that component.
- `updateDataModel`: `{"surfaceId":"<id>","path":"/x","value":<json>}`
- `deleteSurface`: `{"surfaceId":"<id>"}`

A component is one **flat** object: `{"id":"<unique>","component":"<Name>", ...props}`. Never use a `type` key, and never nest props under `"props"`. Children are referenced by id:

- a `childList` slot takes `"children":["a","b"]`;
- a `componentId` slot takes `"child":"a"`.

The runtime **rejects** any component whose props are not in its schema, or whose values fall outside an enum. A rejected component is dropped together with everything inside it, and the rejections are reported in the tool result.

Events (standard `Button`, `Form`, ...) use one of two forms:

- `"onClick":{"event":{"name":"<name>","userMessage":"<text sent as the user's next message>","context":{"field":{"@path":"/form/field"}}}}`. This form goes back to the agent as a user message.
- `"onClick":{"functionCall":{"@call":"<browser function>","args":{...}}}`. This form runs in the browser, and the agent is not told.

`FollowUp` needs no event. Clicking a pill sends the pill's message as the user's next turn.

## 4. Tool result

The web registers no handler for `render_ui`. When the run ends, the runtime itself emits `TOOL_CALL_RESULT` for each `render_ui` call that has no tool message yet. The content looks like this:

```json
{"status":"rendered","applied":12,"calls":0,"rejected":[{"index":3,"reason":"..."}]}
```

If nothing could be parsed, the content is:

```json
{"status":"error","applied":0,"calls":0,"rejected":[],"reason":"operations must be a JSON array of A2UI operation objects; nothing was rendered"}
```

The client keeps this result in the thread history, so the next run carries it as a `tool` message.

## 5. Where the citation check must sit

The middleware validates and forwards each operation **as soon as it is complete in the streamed args**. The agent's trust check (CONTRACTS §11, "Trust rules") must therefore run on the **whole `render_ui` argument object before any `TOOL_CALL_ARGS` for it is emitted**:

1. Buffer the model's tool call.
2. Parse `{"target","operations"}`.
3. Walk every component in `createSurface.components` and `updateComponents.components`, and apply these fixes:
   - `cites` arrays: keep only numbers that are in the register;
   - every string prop: remove invalid inline `[n]`;
   - `SimilarCases.items[].redacted == true`: delete `id`;
   - `IssueCard.link_id`: delete it if it is not in the register;
   - URLs must be relative `/records/...`.
4. If anything was removed, add a line to the `Gaps` component's `items`. If there is no `Gaps` component, add one, and add its id to the root's `children`.
5. Emit the corrected arguments as a single `TOOL_CALL_ARGS` delta (or several), followed by `TOOL_CALL_END`.

Update (CONTRACTS §9b): the agent now does this per component while the model streams. Each complete component is
checked and forwarded as its own `updateComponents` operation (only whole checked operations are ever sent), and
`Gaps` comes last, so the runtime renders each card as soon as it is checked. `tests/progressive-surface.test.tsx`
covers the client side (a root listing children that have not arrived yet).

String props that can hold `[n]` include `Text.text`, `Markdown.content`, `Title.text`, and every string in the custom components (`problem`, `event`, `statement`, `support[]`, `against[]`, `action`, `note`, `summary`, `resolution`, `text`, …).

## 6. Example `render_ui` call (case answer)

```json
{
  "target": "chat",
  "operations": [
    {"version":"1.0","createSurface":{"surfaceId":"case-CS0012345-1","components":[
      {"id":"root","component":"Column","children":["summary","timeline","eng","kb","similar","hyp","steps","gaps","follow"]}
    ]}},
    {"version":"1.0","updateComponents":{"surfaceId":"case-CS0012345-1","components":[
      {"id":"summary","component":"CaseSummary","number":"CS0012345","priority":"P2","state":"In Progress","customer":"Halcyon Health","product":"Portal","version":"8.2.1","sla":"3h left","problem":"Users are signed out and cannot sign back in after session expiry.","cites":[1]},
      {"id":"timeline","component":"Timeline","items":[{"date":"2026-11-12","event":"Opened; 40 users affected","cites":[1]},{"date":"2026-11-13","event":"Work note references PORT-4821","cites":[1,2]}]},
      {"id":"eng","component":"IssueCard","issue_key":"PORT-4821","title":"Refresh token rejected after idle timeout","status":"In Review","fix_version":"8.2.3","release_date":"2026-12-15","link":"verified","cites":[2]},
      {"id":"kb","component":"DocumentCard","doc_id":"DOC-0042","title":"Authentication Runbook v3","applies_to":"Portal 8.x","note":"Section 4: extend the idle timeout as a workaround.","cites":[3]},
      {"id":"similar","component":"SimilarCases","items":[{"id":"CS0011902","summary":"Session drop when token refresh fails after inactivity","resolution":"Runbook workaround","redacted":false,"similarity":0.91,"cites":[4]},{"summary":"Users bounced to sign-in after inactivity","resolution":"Extended idle timeout","redacted":true,"cites":[]}]},
      {"id":"hyp","component":"Hypothesis","statement":"PORT-4821 is the cause.","support":["Same error and version [1]","Explicit reference in a work note [1]"],"against":["Customer IdP differs from the defect report"],"cites":[1,2]},
      {"id":"steps","component":"NextSteps","items":[{"action":"Apply the runbook workaround.","cites":[3]},{"action":"Confirm the identity provider with the customer.","cites":[1]}]},
      {"id":"gaps","component":"Gaps","items":[]},
      {"id":"follow","component":"FollowUp","items":[{"label":"Draft L3 summary","message":"Draft the L3 escalation summary for CS0012345"},{"label":"Other open cases","message":"Show other open cases with this error"}]}
    ]}}
  ]
}
```

**Note on `DocumentCard.id`:** every component already has an `id` key (its component id), so a component prop cannot also be named `id`. The document identifier is therefore the prop **`doc_id`** (and `SimilarCases` items keep `id` inside `items[]`, which is fine). See §7. The exact `FollowUp` item shape is in §8, which is generated from the catalog.

## 7. Custom catalogue (`case-intel`)

The props follow CONTRACTS §11, with one rename that A2UI forces (`DocumentCard.id` → `doc_id`, because `id` is reserved for the component id). See the generated guide in §8 for the exact JSON schema.

| Component | Props |
|---|---|
| `CaseSummary` | `number, priority, state, customer?, product, version, sla?, problem, cites[]` |
| `Timeline` | `items: {date, event, cites[]}[]` |
| `IssueCard` | `issue_key, title, status, fix_version?, release_date?, link: verified\|inferred\|candidate\|none, link_id?, cites[]` |
| `DocumentCard` | `doc_id, title, applies_to?, note?, cites[]` |
| `SimilarCases` | `items: {id?, summary, resolution?, redacted, similarity?, cites[]}[]` |
| `Hypothesis` | `statement, support[], against[], cites[]` |
| `NextSteps` | `items: {action, cites[]}[]` |
| `Gaps` | `items: string[]` |
| `DraftNote` | `audience, text` |

`IssueCard` Confirm/Reject is wired inside the web component: it calls the browser function `reviewLink`. The model does not bind that event. The buttons show only when `link_id` is set and `link` is `inferred` or `candidate`.

`IssueCard` takes the Jira key as `issue_key`, not `key`: React reserves `key`, and spreading it into the component logged a dev warning.

## 8. Generated guide (exact component schemas the model sees)

Generated from `caseUI` with `buildGenerativeUIPrompt` (see `tests/guide.test.ts`; run `GEN_GUIDE=<file> npx vitest run tests/guide.test.ts` to dump the whole guide). The catalogue keeps only these standard components: Card, Column, Row, Title, Text, Markdown, Badge, Table, Chart, Divider, Form, Select, Button, FollowUp. Every other standard component is omitted, which keeps the guide at about 35 KB instead of about 100 KB. A component that is not in this list is **rejected** by the runtime.

Custom components and FollowUp, verbatim from the guide:

```
- **FollowUp**: Suggested next prompts as pills; a click sends the pill's message as the user's next turn, no event needed. At the end of a surface, two to four short items.
  props: {"type":"object","properties":{"items":{"type":"array","items":{"anyOf":[{"type":"string"},{"type":"object","properties":{"label":{"type":"string"},"message":{"type":"string","description":"The text sent when the user clicks. Default: label"}},"required":["label"],"additionalProperties":false}]}},"title":{"type":"string","description":"A caption above the pills"}},"additionalProperties":false}
  event props: {"onFollowUp":{"description":"Sent when the user clicks a pill. The args carry the message of the pill.","parameters":{"type":"object","properties":{"message":{"type":"string","description":"The message of the clicked pill"}},"required":["message"],"additionalProperties":false}}}
- **CaseSummary**: Header card of a case answer: number, priority, state, customer, product+version, SLA position and the one-line problem. Use first in every answer about a case ID. Facts from the live case record only.
  props: {"type":"object","properties":{"number":{"type":"string","description":"Case number, e.g. CS0012345"},"priority":{"type":"string","description":"P1-P4"},"state":{"type":"string"},"customer":{"type":"string"},"product":{"type":"string"},"version":{"type":"string"},"sla":{"type":"string","description":"SLA position, e.g. '3h left' or 'breached'"},"problem":{"type":"string","description":"One-line problem statement from the live case record"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["number","priority","state","product","version","problem"],"additionalProperties":false}
- **Timeline**: Dated events of a case (opened, comments, work notes, status changes), oldest first, each line cited. Use in case answers.
  props: {"type":"object","properties":{"items":{"type":"array","items":{"type":"object","properties":{"date":{"type":"string","description":"YYYY-MM-DD"},"event":{"type":"string"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["date","event"],"additionalProperties":false}}},"required":["items"],"additionalProperties":false}
- **IssueCard**: One Jira issue linked to the case or topic: issue_key, title, status, fix version and release date, and the link label (verified = explicit reference, inferred/candidate = matched, none). One IssueCard per issue. Also use alone to answer a follow-up about one issue (e.g. when a fix ships).
  props: {"type":"object","properties":{"issue_key":{"type":"string","description":"Jira key, e.g. PORT-4821"},"title":{"type":"string"},"status":{"type":"string"},"fix_version":{"type":"string"},"release_date":{"type":"string","description":"Release date of the fix version, YYYY-MM-DD"},"link":{"type":"string","enum":["verified","inferred","candidate","none"],"description":"verified = explicit reference in the record; inferred/candidate = matched; none = no link to the case"},"link_id":{"type":"integer","description":"Link id from get_links / evidence (enables Confirm/Reject)"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["issue_key","title","status","link"],"additionalProperties":false}
- **DocumentCard**: One SharePoint document (runbook, release note, design) that applies, with the version scope and what part is relevant. One per document.
  props: {"type":"object","properties":{"doc_id":{"type":"string","description":"SharePoint document id, e.g. DOC-0042"},"title":{"type":"string"},"applies_to":{"type":"string","description":"Product/version scope the guidance applies to, e.g. 'Portal 8.x'"},"note":{"type":"string","description":"What in the document is relevant (section, workaround)"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["doc_id","title"],"additionalProperties":false}
- **SimilarCases**: Past or open cases with the same problem and the resolution used. Items with redacted: true are other customers' cases: give summary and resolution only, never an id.
  props: {"type":"object","properties":{"items":{"type":"array","items":{"type":"object","properties":{"id":{"type":["string","null"],"description":"Case number; omit for redacted items"},"summary":{"type":"string"},"resolution":{"type":"string"},"redacted":{"type":"boolean","description":"true = another customer's case: technical resolution only, no id"},"similarity":{"type":"number"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["summary","redacted"],"additionalProperties":false}}},"required":["items"],"additionalProperties":false}
- **Hypothesis**: A likely cause, always shown labelled as a hypothesis, with supporting and conflicting evidence. One per hypothesis.
  props: {"type":"object","properties":{"statement":{"type":"string"},"support":{"type":"array","items":{"type":"string"},"description":"Evidence for, each may cite [n]"},"against":{"type":"array","items":{"type":"string"},"description":"Evidence against or not yet confirmed"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["statement","support","against"],"additionalProperties":false}
- **NextSteps**: Numbered concrete actions for the engineer, each tied to evidence.
  props: {"type":"object","properties":{"items":{"type":"array","items":{"type":"object","properties":{"action":{"type":"string"},"cites":{"type":"array","items":{"type":"integer"},"description":"Evidence numbers n backing this item (state.evidence[n-1])","default":[]}},"required":["action"],"additionalProperties":false}}},"required":["items"],"additionalProperties":false}
- **Gaps**: What is missing: sources that did not answer, records the user cannot access, truncated results, removed citations. Required in every answer; items: [] shows 'No gaps'.
  props: {"type":"object","properties":{"items":{"type":"array","items":{"type":"string"},"description":"Sources not reached, access denied, truncation, removed citations. [] = no gaps"}},"required":["items"],"additionalProperties":false}
- **DraftNote**: An editable draft (escalation note, customer update) the user copies. Nothing is sent or written anywhere. Use for draft/escalation requests.
  props: {"type":"object","properties":{"audience":{"type":"string","description":"e.g. L3, customer, team lead"},"text":{"type":"string","description":"Plain-text draft; the user edits and copies it, nothing is sent"}},"required":["audience","text"],"additionalProperties":false}
```

Standard props worth knowing (see the full guide for the rest):
- `Text`: `text` (inline markdown; the web turns `[n]` into citation links), `size` (`3xs`..`lg`), `weight`, `strong`.
- `Markdown`: `text` (block markdown; `[n]` becomes a citation link).
- `Title`: `text`, `size`.
- `Table`: `columns: (string | {label, align?})[]`, `rows: (string|number)[][]`, `caption?`.
- `Chart`: `chartType: bar|line|area|scatter|pie|donut`, `data: object[]`, `xKey`, `series: (string | {key,label?,color?})[]`, `yAxis?: {label,min,max}`.
- `Badge`: `text`, `color` (secondary|success|danger|warning|info|discovery).
- `Form` (`children` slot, `onSubmit` event), `Select` (`label`, `options`, `value` bound with `{"@path":"/form/x"}`), and `Button` (`label`, `variant`, `submit`, `onClick` event).

## 9. Scope form example (replaces `ask_scope`)

```json
{"target":"chat","operations":[
  {"version":"1.0","createSurface":{"surfaceId":"scope-sla-1","dataModel":{"form":{"group":"All my groups","product":"All products","quarter":"Q3 2026"}},
   "components":[{"id":"root","component":"Form","children":["q","group","product","quarter","go"],
     "onSubmit":{"event":{"name":"scope","userMessage":"Use this scope for the SLA question","context":{"group":{"@path":"/form/group"},"product":{"@path":"/form/product"},"quarter":{"@path":"/form/quarter"}}}}}]}},
  {"version":"1.0","updateComponents":{"surfaceId":"scope-sla-1","components":[
    {"id":"q","component":"Text","text":"For which scope?","strong":true},
    {"id":"group","component":"Select","label":"Assignment group","options":["All my groups","Portal Support","Billing Support"],"value":{"@path":"/form/group"}},
    {"id":"product","component":"Select","label":"Product","options":["All products","Portal","Billing","Reporting"],"value":{"@path":"/form/product"}},
    {"id":"quarter","component":"Select","label":"Quarter","options":["Q3 2026","Q2 2026"],"value":{"@path":"/form/quarter"}},
    {"id":"go","component":"Button","label":"Continue","variant":"primary","submit":true}
  ]}}
]}
```

When the user submits, the agent receives the event as a user message. Its first line is the `userMessage`, and the event name and context values come with it.

## 10. Analytics example

```json
{"version":"1.0","updateComponents":{"surfaceId":"sla-q3-1","components":[
  {"id":"head","component":"Title","text":"Q3 2026: 412 of 6,180 cases breached SLA (6.7%)"},
  {"id":"chart","component":"Chart","chartType":"bar","xKey":"product","series":[{"key":"cases","label":"Cases"},{"key":"breached","label":"Breached"}],
   "data":[{"product":"Portal","cases":2950,"breached":236},{"product":"Billing","cases":1870,"breached":112}]},
  {"id":"table","component":"Table","columns":["Product","Cases","Breached","Rate"],"rows":[["Portal",2950,236,"8.0%"],["Billing",1870,112,"6.0%"]]},
  {"id":"basis","component":"Text","size":"xs","text":"Exact counts from ServiceNow aggregation over cases you can see. Period 2026-07-01 to 2026-09-30. [1]"}
]}}
```
