import Link from "next/link";
import { notFound, redirect } from "next/navigation";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Header } from "@/components/Header";
import { WatchButton } from "@/components/WatchButton";
import { getSession } from "@/lib/auth/session";
import { sourcesFetch } from "@/lib/upstream";

// Record viewer (CONTRACTS §6). Fetches the record as the signed-in user; not-found and
// access-denied are indistinguishable (both 404).

type Dict = Record<string, unknown>;
type RecordResponse = {
  source: string;
  record_type: string;
  id: string;
  title?: string;
  updated_at?: string;
  record?: Dict;
  journal?: { id?: number; kind?: string; restricted?: boolean; author?: string; body?: string; created_at?: string }[];
  comments?: { id?: number; author?: string; body?: string; created_at?: string }[];
  issue_links?: { key: string; relation?: string; link_type?: string; summary?: string; status?: string }[];
  links?: { link_id?: number; source: string; id: string; link_type?: string; status?: string; confidence?: number; method?: string }[];
};

const SOURCES = new Set(["servicenow", "jira", "sharepoint"]);
const HIDDEN = new Set(["content", "description", "resolution_notes", "fix_version_details", "short_description", "summary", "title"]);
const LABEL: Record<string, string> = { servicenow: "ServiceNow case", jira: "Jira issue", sharepoint: "SharePoint document" };

function fmt(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (Array.isArray(v)) return v.length ? v.map(fmt).join(", ") : "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "object") return JSON.stringify(v);
  const s = String(v);
  if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(s)) return `${s.slice(0, 10)} ${s.slice(11, 16)} UTC`;
  return s;
}

function Fields({ record }: { record: Dict }) {
  const entries = Object.entries(record).filter(([k]) => !HIDDEN.has(k));
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
      {entries.map(([k, v]) => (
        <div key={k} className="flex gap-2 border-b border-slate-100 py-1">
          <dt className="w-36 shrink-0 text-xs uppercase tracking-wide text-slate-500">{k.replaceAll("_", " ")}</dt>
          <dd className="min-w-0 break-words text-slate-800">{fmt(v)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{title}</h2>
      {children}
    </section>
  );
}

function Text({ value }: { value: unknown }) {
  if (typeof value !== "string" || !value) return null;
  return <p className="whitespace-pre-wrap text-sm text-slate-800">{value}</p>;
}

export default async function RecordPage({ params }: { params: Promise<{ source: string; id: string }> }) {
  const session = await getSession();
  const { source, id } = await params;
  if (!session) redirect(`/login?next=${encodeURIComponent(`/records/${source}/${id}`)}`);
  if (!SOURCES.has(source) || !/^[A-Za-z0-9-]{1,40}$/.test(id)) notFound();

  const res = await sourcesFetch(`/records/${source}/${encodeURIComponent(id)}`, { bearer: `Bearer ${session.token}` });
  if (res && (res.status === 404 || res.status === 403)) notFound();
  if (!res || !res.ok) {
    return (
      <div className="flex min-h-dvh flex-col">
        <Header user={session.user} />
        <main className="mx-auto w-full max-w-4xl p-6">
          <p role="alert" className="rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
            The {LABEL[source]} service did not respond. Try again in a moment.
          </p>
        </main>
      </div>
    );
  }
  const data = (await res.json()) as RecordResponse;
  // Jira issues can be watched (CONTRACTS §8b); know whether this user already watches it.
  let watching = false;
  if (source === "jira") {
    const w = await sourcesFetch("/watches", { bearer: `Bearer ${session.token}` });
    const items = w?.ok ? ((await w.json()) as { items?: { issue_key: string }[] }).items ?? [] : [];
    watching = items.some((i) => i.issue_key === data.id);
  }
  const rec: Dict = data.record ?? {};
  const description = rec.description ?? rec.short_description;

  return (
    <div className="flex min-h-dvh flex-col bg-slate-50">
      <Header user={session.user} />
      <main className="mx-auto flex w-full max-w-4xl flex-col gap-4 p-6">
        <div>
          <p className="text-xs uppercase tracking-wider text-slate-500">{LABEL[source]}</p>
          <h1 className="text-xl font-semibold text-slate-900">
            {data.id} <span className="font-normal text-slate-600">— {data.title}</span>
          </h1>
          {data.updated_at && <p className="text-xs text-slate-500">Updated {fmt(data.updated_at)}</p>}
          {source === "jira" && (
            <div className="mt-2">
              <WatchButton issueKey={data.id} initialWatching={watching} />
            </div>
          )}
        </div>

        {data.record_type === "document" ? (
          <>
            <Section title="Details">
              <Fields record={rec} />
            </Section>
            <Section title="Content">
              <article className="doc-markdown text-sm text-slate-800">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{String(rec.content ?? "")}</ReactMarkdown>
              </article>
            </Section>
          </>
        ) : (
          <>
            <Section title="Fields">
              <Fields record={rec} />
            </Section>
            {typeof description === "string" && description && (
              <Section title="Description">
                <Text value={description} />
              </Section>
            )}
            {typeof rec.resolution_notes === "string" && rec.resolution_notes && (
              <Section title="Resolution notes">
                <Text value={rec.resolution_notes} />
              </Section>
            )}
          </>
        )}

        {data.journal && (
          <Section title={`Journal (${data.journal.length})`}>
            {data.journal.length === 0 ? (
              <p className="text-sm italic text-slate-500">No journal entries you can see.</p>
            ) : (
              <ol className="space-y-3 border-l border-slate-200 pl-4">
                {data.journal.map((j, i) => (
                  <li key={j.id ?? i}>
                    <p className="text-xs text-slate-500">
                      {fmt(j.created_at)} · {j.author ?? "unknown"} ·{" "}
                      <span className={j.kind === "work_note" ? "text-violet-700" : "text-slate-700"}>
                        {j.kind === "work_note" ? "work note" : "comment"}
                      </span>
                      {j.restricted && <span className="ml-1 text-red-700">· restricted</span>}
                    </p>
                    <Text value={j.body} />
                  </li>
                ))}
              </ol>
            )}
          </Section>
        )}

        {data.comments && (
          <Section title={`Comments (${data.comments.length})`}>
            {data.comments.length === 0 ? (
              <p className="text-sm italic text-slate-500">No comments.</p>
            ) : (
              <ol className="space-y-3">
                {data.comments.map((c, i) => (
                  <li key={c.id ?? i}>
                    <p className="text-xs text-slate-500">
                      {fmt(c.created_at)} · {c.author ?? "unknown"}
                    </p>
                    <Text value={c.body} />
                  </li>
                ))}
              </ol>
            )}
          </Section>
        )}

        {data.issue_links && data.issue_links.length > 0 && (
          <Section title="Issue links">
            <ul className="space-y-1 text-sm">
              {data.issue_links.map((l, i) => (
                <li key={`${l.key}-${i}`}>
                  <span className="text-slate-500">{l.relation ?? l.link_type}</span>{" "}
                  <Link className="text-blue-700 hover:underline" href={`/records/jira/${encodeURIComponent(l.key)}`}>
                    {l.key}
                  </Link>{" "}
                  {l.summary} {l.status && <span className="text-xs text-slate-500">({l.status})</span>}
                </li>
              ))}
            </ul>
          </Section>
        )}

        {data.links && data.links.length > 0 && (
          <Section title="Cross-system links">
            <ul className="space-y-1 text-sm">
              {data.links.map((l, i) => (
                <li key={`${l.link_id ?? i}`}>
                  <Link className="text-blue-700 hover:underline" href={`/records/${l.source}/${encodeURIComponent(l.id)}`}>
                    {l.id}
                  </Link>{" "}
                  <span className="text-xs text-slate-500">
                    {[l.link_type, l.status, l.method, typeof l.confidence === "number" ? `confidence ${l.confidence.toFixed(2)}` : null]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </main>
    </div>
  );
}
