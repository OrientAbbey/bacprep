import { describe, expect, it } from "vitest";
import { AVATAR_MAX_OCTETS, controlerAvatar } from "./avatar";

describe("controlerAvatar", () => {
  it("accepte JPEG, PNG et WebP jusqu'à 2 Mo inclus", () => {
    for (const type of ["image/jpeg", "image/png", "image/webp"]) {
      expect(controlerAvatar({ type, size: 1 })).toBeNull();
      expect(controlerAvatar({ type, size: AVATAR_MAX_OCTETS })).toBeNull();
    }
  });
  it("refuse un autre type (SVG, GIF, HEIC, PDF, type vide)", () => {
    for (const type of ["image/svg+xml", "image/gif", "image/heic", "application/pdf", "text/html", ""]) {
      expect(controlerAvatar({ type, size: 1000 })).toBe("type");
    }
  });
  it("refuse au-delà de 2 Mo", () => {
    expect(controlerAvatar({ type: "image/png", size: AVATAR_MAX_OCTETS + 1 })).toBe("poids");
  });
  it("le type est examiné avant le poids", () => {
    expect(controlerAvatar({ type: "image/gif", size: AVATAR_MAX_OCTETS * 10 })).toBe("type");
  });
});
