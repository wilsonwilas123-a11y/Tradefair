// Jest global type declarations for type-checking test files
declare const test: (name: string, fn: () => void | Promise<void>) => void;

declare const expect: {
  <T>(actual: T): {
    toBe(expected: T): void;
    toBeGreaterThanOrEqual(n: number): void;
    toBeGreaterThan(n: number): void;
    toBeLessThan(n: number): void;
    toHaveProperty(key: string): void;
  };
};