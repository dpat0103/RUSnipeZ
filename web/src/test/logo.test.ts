/// <reference types="node" />
import { statSync } from "node:fs";
import { expect, it } from "vitest";

it("the logos every visitor downloads stay small", () => {
  expect(statSync("public/logo-small.png").size).toBeLessThan(10_000);
  expect(statSync("public/logo.png").size).toBeLessThan(50_000);
});
