import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { listInboxThreads } from "@/api/inboxApi";
import { useRequestGuard } from "@/hooks/useRequestGuard";

const EMPTY = {
  threads: [],
  counts: { needsReply: 0 },
  services: [],
};

/**
 * Loads the Inbox thread list for the given filters; unset filters are not
 * sent. Responses from superseded requests are dropped. `drop` takes rows out
 * of the list at once, ahead of the next refresh.
 *
 * @param {{service?: string, needsReply?: boolean, archived?: boolean,
 *   q?: string, userId?: string}} filters
 * @returns {{data: object, loading: boolean, loadFailed: boolean,
 *   refresh: () => Promise<void>,
 *   drop: (threadIds: number[]) => void}}
 */
export const useInboxThreads = ({
  service,
  needsReply,
  archived,
  q,
  userId,
}) => {
  const { begin, isCurrent } = useRequestGuard();
  const [data, setData] = useState(EMPTY);
  const [loading, setLoading] = useState(true);
  // The latest read failed: what `data` holds is not an answer to the
  // current filters -- empty on a first load, another filter's otherwise.
  const [loadFailed, setLoadFailed] = useState(false);

  const refresh = useCallback(async () => {
    const params = {};
    if (service) params.service = service;
    if (needsReply) params.needsReply = true;
    if (archived) params.archived = true;
    if (q) params.q = q;
    if (userId) params.userId = Number(userId);
    const seq = begin();
    try {
      const res = await listInboxThreads(params);
      if (isCurrent(seq)) {
        setData(res.data ?? EMPTY);
        setLoadFailed(false);
      }
    } catch (e) {
      if (isCurrent(seq)) {
        toast.error(e.message);
        setLoadFailed(true);
      }
    } finally {
      if (isCurrent(seq)) setLoading(false);
    }
  }, [service, needsReply, archived, q, userId, begin, isCurrent]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const drop = useCallback((threadIds) => {
    const gone = new Set(threadIds);
    setData((cur) => ({
      ...cur,
      threads: cur.threads.filter((t) => !gone.has(t.threadId)),
    }));
  }, []);

  return { data, loading, loadFailed, refresh, drop };
};
