/**
 * Jest global type declarations for type-checking test files.
 *
 * This project has no `@types/jest` (and `jest-expo` is deliberately not a dependency, per
 * `jest.setup.js`), so `npx tsc --noEmit` would otherwise fail on every suite. Only the matchers the
 * suites actually use are declared; adding one here is cheaper than adding a dependency.
 */
declare const test: (name: string, fn: () => void | Promise<void>) => void;
declare const it: (name: string, fn: () => void | Promise<void>) => void;
declare const describe: (name: string, fn: () => void) => void;
declare const beforeEach: (fn: () => void | Promise<void>) => void;
declare const afterEach: (fn: () => void | Promise<void>) => void;

/** The handful of jest APIs the suites use, without pulling in @types/jest for one file each. */
declare const jest: {
  fn(impl?: (...args: any[]) => any): any;
  mock(path: string, factory?: () => unknown): void;
  spyOn(object: object, method: string): any;
  useFakeTimers(): void;
  useRealTimers(): void;
  advanceTimersByTime(ms: number): void;
};
declare function require(id: string): any;

interface Matchers<T> {
  toBe(expected: T): void;
  toStrictEqual(expected: unknown): void;
  toBeGreaterThanOrEqual(n: number): void;
  toBeGreaterThan(n: number): void;
  toBeLessThan(n: number): void;
  toBeLessThanOrEqual(n: number): void;
  toHaveProperty(key: string): void;
  toEqual(expected: unknown): void;
  toContain(expected: unknown): void;
  toBeUndefined(): void;
  toBeCloseTo(n: number, digits?: number): void;
  toBeNull(): void;
  toBeTruthy(): void;
  toBeFalsy(): void;
  toMatch(pattern: RegExp | string): void;
  toHaveBeenCalled(): void;
  toHaveBeenCalledTimes(n: number): void;
  rejects: { toThrow(message?: string): Promise<void> };
  not: Matchers<T>;
}

declare const expect: {
  <T>(actual: T): Matchers<T>;
};
