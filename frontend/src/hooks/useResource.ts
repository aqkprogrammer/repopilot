"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "@/lib/api";

export interface Resource<T> {
  data: T | undefined;
  error: ApiError | undefined;
  reload: () => Promise<void>;
}

/** A poll interval in ms, or a function of the current data (return null to stop polling). */
export type Poll<T> = number | null | ((data: T | undefined) => number | null);

/** Fetch data when `deps` change and optionally keep polling. */
export function useResource<T>(fetcher: () => Promise<T>, deps: unknown[], poll?: Poll<T>): Resource<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError>();
  const fetcherRef = useRef(fetcher);

  useEffect(() => {
    fetcherRef.current = fetcher;
  });

  const reload = useCallback(async () => {
    try {
      const value = await fetcherRef.current();
      setData(value);
      setError(undefined);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, "unknown", String(err)));
    }
  }, []);

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  const interval = typeof poll === "function" ? poll(data) : (poll ?? null);
  useEffect(() => {
    if (!interval) return;
    const timer = setInterval(() => void reload(), interval);
    return () => clearInterval(timer);
  }, [interval, reload]);

  return { data, error, reload };
}
