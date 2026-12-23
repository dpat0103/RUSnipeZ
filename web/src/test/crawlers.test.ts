/// <reference types="node" />
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// Vercel rewrites any missing file to index.html, so without these files crawlers
// get the app's HTML. Vite copies public/ into the build unchanged.
const read = (name: string) => readFileSync(`public/${name}`, "utf8");

describe("files for search engines", () => {
  it("robots.txt is plain rules that point at the sitemap", () => {
    const robots = read("robots.txt");
    expect(robots).toMatch(/^User-agent: \*/);
    expect(robots).toContain("Sitemap: https://rusnipez.com/sitemap.xml");
  });

  it("the sitemap lists every page", () => {
    const xml = new DOMParser().parseFromString(read("sitemap.xml"), "application/xml");
    const pages = [...xml.getElementsByTagName("loc")].map((loc) => new URL(loc.textContent!).pathname);
    expect(pages).toEqual(["/", "/search", "/insights", "/how-it-works"]);
  });
});
