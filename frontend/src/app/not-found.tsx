import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex flex-col items-center gap-3 py-24 text-center">
      <p className="font-mono text-sm text-faint">404</p>
      <h1 className="text-xl font-semibold">This page does not exist</h1>
      <Link href="/" className="text-sm text-accent hover:underline">Back to repositories</Link>
    </div>
  );
}
