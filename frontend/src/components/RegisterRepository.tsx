"use client";

import { type FormEvent, useState } from "react";

import { api, ApiError } from "@/lib/api";

import { Button, ErrorState, inputClass } from "./ui";

export function RegisterRepository({ onRegistered }: { onRegistered: () => void }) {
  const [source, setSource] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string>();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setError(undefined);
    try {
      await api.registerRepository(source.trim());
      setSource("");
      onRegistered();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not register repository");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-3">
      <div className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="source" className="sr-only">
          Repository URL or path
        </label>
        <input
          id="source"
          required
          value={source}
          onChange={(e) => setSource(e.target.value)}
          placeholder="https://github.com/owner/repo  or  /absolute/path/to/repo"
          className={inputClass}
        />
        <Button type="submit" variant="primary" loading={submitting} className="shrink-0">
          Index repository
        </Button>
      </div>
      {error && <ErrorState message={error} />}
    </form>
  );
}
