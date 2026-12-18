import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import {
  archiveInboxThread,
  assignInboxThread,
  getInboxThread,
  moveInboxThread,
  replyToInboxThread,
  unarchiveInboxThread,
} from "@/api/inboxApi";
import { useRequestGuard } from "@/hooks/useRequestGuard";
import { serviceOf } from "@/pages/Inbox/inboxDisplay";

const statusOf = (e) => e?.response?.status;

/**
 * Loads one Inbox thread and exposes its write actions.
 *
 * Every successful write replaces the thread with the returned detail and
 * calls `onChanged`. A successful assign takes the thread out of the Inbox,
 * so it toasts and calls `onGone` instead. A 400 while loading means the
 * thread is gone or no longer visible, which also calls `onGone`. A 409 on reply sets `stale` and
 * reloads, keeping the caller's draft untouched.
 *
 * @param {number|null} threadId - Selected thread, or null.
 * @param {{onChanged: () => void, onGone: () => void}} callbacks
 * @returns {{thread: object|null, loading: boolean, loadFailed: boolean,
 *   retry: () => void, stale: boolean,
 *   reply: (html: string) => Promise<boolean>, archive: Function,
 *   unarchive: Function, assign: (body: object) => Promise<boolean>,
 *   move: (service: string) => Promise<void>,
 *   pending: boolean}}
 */
export const useInboxThread = (threadId, { onChanged, onGone }) => {
  const { begin, isCurrent } = useRequestGuard();
  const [thread, setThread] = useState(null);
  const [loading, setLoading] = useState(false);
  // The thread could not be read, for a reason other than its being gone.
  const [loadFailed, setLoadFailed] = useState(false);
  const [stale, setStale] = useState(false);
  const [pendingId, setPendingId] = useState(null);
  const selectedRef = useRef(threadId);
  const busyRef = useRef(null);
  selectedRef.current = threadId;

  const load = useCallback(async () => {
    const seq = begin();
    if (threadId == null) return;
    try {
      const { data } = await getInboxThread(threadId);
      if (isCurrent(seq)) {
        setThread(data);
        setLoadFailed(false);
      }
    } catch (e) {
      if (!isCurrent(seq)) return;
      if (statusOf(e) === 400) onGone();
      else {
        toast.error(e.message);
        setLoadFailed(true);
      }
    } finally {
      if (isCurrent(seq)) setLoading(false);
    }
  }, [threadId, begin, isCurrent, onGone]);

  useEffect(() => {
    setThread(null);
    setStale(false);
    setLoadFailed(false);
    setLoading(threadId != null);
    load();
  }, [threadId]); // eslint-disable-line react-hooks/exhaustive-deps

  const retry = () => {
    setLoadFailed(false);
    setLoading(true);
    load();
  };

  // Runs one write for the thread open now. The response is applied only
  // while that thread is still the open one, and it supersedes any load that
  // started earlier.
  const guarded = async (run) => {
    const id = threadId;
    if (busyRef.current === id) return false;
    busyRef.current = id;
    setPendingId(id);
    try {
      return await run(id, () => selectedRef.current === id);
    } finally {
      if (busyRef.current === id) busyRef.current = null;
      setPendingId((cur) => (cur === id ? null : cur));
    }
  };

  const apply = (data) => {
    begin();
    setThread(data);
    setLoading(false);
  };

  const write = (call) =>
    guarded(async (id, stillOpen) => {
      try {
        const { data } = await call(id);
        if (stillOpen()) apply(data);
        onChanged();
        return true;
      } catch (e) {
        if (stillOpen()) toast.error(e.message);
        return false;
      }
    });

  const reply = (body) =>
    guarded(async (id, stillOpen) => {
      try {
        const { data } = await replyToInboxThread(id, {
          body,
          lastSeenMessageId: thread.latestMessageId,
        });
        if (stillOpen()) {
          apply(data);
          setStale(false);
        }
        onChanged();
        return true;
      } catch (e) {
        if (!stillOpen()) return false;
        if (statusOf(e) === 409) {
          setStale(true);
          await load();
        } else {
          toast.error(e.message);
        }
        return false;
      }
    });

  const assign = (body) =>
    guarded(async (id, stillOpen) => {
      try {
        await assignInboxThread(id, body);
      } catch (e) {
        if (stillOpen()) toast.error(e.message);
        return false;
      }
      toast.success(serviceOf(thread?.service).file?.done);
      if (stillOpen()) onGone();
      else onChanged();
      return true;
    });

  const move = async (service) => {
    if (await write((id) => moveInboxThread(id, service))) {
      if (selectedRef.current === threadId) await load();
    }
  };

  return {
    thread,
    loading,
    loadFailed,
    retry,
    stale,
    pending: pendingId != null && pendingId === threadId,
    reply,
    archive: async () => {
      if (await write((id) => archiveInboxThread(id))) {
        toast.success("Archived. It comes back when they write again.");
      }
    },
    unarchive: () => write((id) => unarchiveInboxThread(id)),
    assign,
    move,
  };
};
