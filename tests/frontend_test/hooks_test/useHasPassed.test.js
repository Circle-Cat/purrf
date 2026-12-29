import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { useHasPassed } from "@/hooks/useHasPassed";

describe("useHasPassed", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2030-01-01T12:00:00Z"));
  });
  afterEach(() => vi.useRealTimers());

  it("is false without a time", () => {
    const { result } = renderHook(() => useHasPassed(undefined));
    expect(result.current).toBe(false);
  });

  it("is true at the time itself", () => {
    const { result } = renderHook(() => useHasPassed("2030-01-01T12:00:00Z"));
    expect(result.current).toBe(true);
  });

  it("turns true when the time comes, with no re-render from outside", () => {
    const { result } = renderHook(() => useHasPassed("2030-01-01T12:05:00Z"));
    act(() => vi.advanceTimersByTime(5 * 60 * 1000 - 1));
    expect(result.current).toBe(false);
    act(() => vi.advanceTimersByTime(1));
    expect(result.current).toBe(true);
  });

  it("waits out a time many timers away", () => {
    const { result } = renderHook(() => useHasPassed("2030-02-15T12:00:00Z"));
    act(() => vi.advanceTimersByTime(30 * 24 * 60 * 60 * 1000));
    expect(result.current).toBe(false);
    act(() => vi.advanceTimersByTime(15 * 24 * 60 * 60 * 1000));
    expect(result.current).toBe(true);
  });

  it("follows a time that is moved", () => {
    const { result, rerender } = renderHook(({ at }) => useHasPassed(at), {
      initialProps: { at: "2030-01-01T12:05:00Z" },
    });
    rerender({ at: "2030-01-01T12:10:00Z" });
    act(() => vi.advanceTimersByTime(5 * 60 * 1000));
    expect(result.current).toBe(false);
    act(() => vi.advanceTimersByTime(5 * 60 * 1000));
    expect(result.current).toBe(true);
    rerender({ at: "2030-01-01T13:00:00Z" });
    expect(result.current).toBe(false);
  });

  it("sets no timer for an invalid time", () => {
    const { result } = renderHook(() => useHasPassed("not a date"));
    expect(result.current).toBe(false);
    expect(vi.getTimerCount()).toBe(0);
  });
});
