import { describe, expect, it } from "vitest";
import { checkDimensions, checkFile, formatBytes, DEFAULT_LIMITS } from "./validate";

describe("checkFile", () => {
  it("accepts PNG, JPEG and WebP within the size limit", () => {
    for (const type of ["image/png", "image/jpeg", "image/webp"])
      expect(checkFile({ name: "base", type, size: 1000 })).toBeNull();
  });
  it("falls back to the extension when the browser gives no type", () => {
    expect(checkFile({ name: "base.JPG", type: "", size: 10 })).toBeNull();
    expect(checkFile({ name: "base.gif", type: "", size: 10 })).toMatch(/not a PNG/);
  });
  it("rejects other types, empty and oversized files", () => {
    expect(checkFile({ name: "a.gif", type: "image/gif", size: 10 })).toMatch(/not a PNG/);
    expect(checkFile({ name: "a.pdf", type: "application/pdf", size: 10 })).toMatch(/not a PNG/);
    expect(checkFile({ name: "a.png", type: "image/png", size: 0 })).toMatch(/empty/);
    expect(checkFile({ name: "a.png", type: "image/png", size: DEFAULT_LIMITS.max_bytes + 1 })).toMatch(/limit/);
  });
});

describe("checkDimensions", () => {
  it("enforces the minimum and maximum side", () => {
    expect(checkDimensions(1280, 720)).toBeNull();
    expect(checkDimensions(640, 400)).toMatch(/at least 480/);
    expect(checkDimensions(9000, 1000)).toMatch(/larger/);
  });
});

it("formats sizes", () => {
  expect(formatBytes(512)).toBe("512 B");
  expect(formatBytes(2048)).toBe("2 KB");
  expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
});
