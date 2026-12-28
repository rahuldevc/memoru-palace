"use client";

import { AlertTriangle } from "lucide-react";

export default function ErrorPage({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="route-error">
      <AlertTriangle />
      <p className="eyebrow">APPLICATION ERROR</p>
      <h1>Memory Palace hit an unexpected problem.</h1>
      <p>{error.message}</p>
      <button className="button primary" onClick={reset}>Try again</button>
    </main>
  );
}
