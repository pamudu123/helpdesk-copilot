import Link from "next/link";

export default function RecordNotFound() {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-slate-50 p-6">
      <div className="max-w-md rounded-lg border border-slate-200 bg-white p-6 text-center shadow-sm">
        <h1 className="text-lg font-semibold text-slate-900">Record not found or you do not have access</h1>
        <p className="mt-2 text-sm text-slate-600">
          Check the identifier. If you expected to see this record, ask its owner for access.
        </p>
        <Link href="/" className="btn-primary mt-4">
          Back to Case Intelligence
        </Link>
      </div>
    </main>
  );
}
