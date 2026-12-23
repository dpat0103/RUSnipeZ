/// <reference types="node" />
import { readFileSync } from "node:fs";
import { expect, it } from "vitest";

it("shared links have a preview card whose image exists at the declared size", () => {
  const page = new DOMParser().parseFromString(readFileSync("index.html", "utf8"), "text/html");
  const meta = (name: string) =>
    page.querySelector(`meta[property="${name}"], meta[name="${name}"]`)?.getAttribute("content");

  for (const name of ["og:title", "og:description", "og:url", "og:type", "twitter:card"]) {
    expect(meta(name), name).toBeTruthy();
  }
  const image = new URL(meta("og:image")!);
  expect(image.origin).toBe("https://rusnipez.com");
  const png = readFileSync(`public${image.pathname}`);
  // A PNG stores its width and height as big-endian integers at bytes 16 and 20.
  expect([png.readUInt32BE(16), png.readUInt32BE(20)].map(String)).toEqual([
    meta("og:image:width"),
    meta("og:image:height"),
  ]);
});
