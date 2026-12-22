import { useCallback, useEffect, useRef, useState } from "react";

const queryCache = new Map<string, unknown>();

export function clearQueryCache(): void {
  queryCache.clear();
}

export interface CachedQueryState<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  refresh: () => void;
}

export function useCachedQuery<T>(
  key: string,
  fetcher: () => Promise<T>,
): CachedQueryState<T> {
  const cached = queryCache.has(key) ? (queryCache.get(key) as T) : null;
  const [data, setData] = useState<T | null>(cached);
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState<boolean>(cached === null);
  const [reloadToken, setReloadToken] = useState<number>(0);
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  const refresh = useCallback(() => {
    queryCache.delete(key);
    setReloadToken((n) => n + 1);
  }, [key]);

  useEffect(() => {
    let active = true;

    if (queryCache.has(key)) {
      setData(queryCache.get(key) as T);
      setError(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    setError(null);

    fetcherRef
      .current()
      .then((result) => {
        if (!active) return;
        queryCache.set(key, result);
        setData(result);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err : new Error("Unknown error"));
        setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [key, reloadToken]);

  return { data, error, loading, refresh };
}
