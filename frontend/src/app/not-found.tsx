import Link from "next/link";

export default function NotFound() {
  return (
    <div className="py-16 text-center space-y-4">
      <h1 className="text-2xl font-bold text-slate-100">Page Not Found</h1>
      <p className="text-sm text-slate-400">
        The requested incident, investigation, or resource route does not exist.
      </p>
      <Link
        href="/"
        className="inline-block px-4 py-2 rounded bg-sky-600 hover:bg-sky-500 text-xs font-semibold text-white"
      >
        Return to Dashboard
      </Link>
    </div>
  );
}
