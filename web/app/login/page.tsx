import { signIn } from "@/lib/auth/actions";
import { DEMO_USERS } from "@/lib/auth/users";

export const metadata = { title: "Sign in · Case Intelligence" };

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string; error?: string }>;
}) {
  const { next, error } = await searchParams;
  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-100 p-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-lg font-semibold text-slate-900">Case Intelligence</h1>
        <p className="mt-1 text-sm text-slate-600">
          Development sign-in. Choose a demo user — each sees different customers and restricted records.
        </p>
        {error && <p className="mt-3 rounded bg-red-50 p-2 text-sm text-red-700">Sign-in failed. Pick one of the users below.</p>}
        <form action={signIn} className="mt-4 space-y-2">
          <input type="hidden" name="next" value={next ?? "/"} />
          {DEMO_USERS.map((u) => (
            <button
              key={u.key}
              type="submit"
              name="user"
              value={u.key}
              className="flex w-full flex-col items-start rounded-lg border border-slate-200 px-4 py-3 text-left transition hover:border-blue-400 hover:bg-blue-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              <span className="text-sm font-medium text-slate-900">
                {u.name} <span className="font-normal text-slate-500">· {u.title}</span>
              </span>
              <span className="text-xs text-slate-500">{u.email}</span>
              <span className="mt-0.5 text-xs text-slate-400">{u.scope}</span>
            </button>
          ))}
        </form>
        <p className="mt-4 text-xs text-slate-400">Dev login only. Production uses the organisation&apos;s identity provider.</p>
      </div>
    </main>
  );
}
