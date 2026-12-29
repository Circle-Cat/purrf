import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useHasStarted } from "@/hooks/useHasStarted";

describe("useHasStarted", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2030-01-01T12:00:00Z"));
  });
  afterEach(() => vi.useRealTimers());

  it("is false without a start time", () => {
    const { result } = renderHook(() => useHasStarted(undefined));
    expect(result.current).toBe(false);
  });

  it("is true at the start time itself", () => {
    const { result } = renderHook(() => useHasStarted("2030-01-01T12:00:00Z"));
    expect(result.current).toBe(true);
  });

  it("turns true when the time comes, with no re-render from outside", () => {
    const { result } = renderHook(() => useHasStarted("2030-01-01T12:05:00Z"));
    act(() => vi.advanceTimersByTime(5 * 60 * 1000 - 1));
    expect(result.current).toBe(false);
    act(() => vi.advanceTimersByTime(1));
    expect(result.current).toBe(true);
  });

  it("waits out a start further away than one timer can hold", () => {
    const { result } = renderHook(() => useHasStarted("2030-02-15T12:00:00Z"));
    act(() => vi.advanceTimersByTime(30 * 24 * 60 * 60 * 1000));
    expect(result.current).toBe(false);
    act(() => vi.advanceTimersByTime(15 * 24 * 60 * 60 * 1000));
    expect(result.current).toBe(true);
  });
});
