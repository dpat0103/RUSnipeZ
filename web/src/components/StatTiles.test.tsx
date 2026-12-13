import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Stats } from "../api/types";
import { StatTiles } from "./StatTiles";

const NOW = Date.parse("2026-11-16T14:10:00Z");
const stats: Stats = {
  sectionsTracked: 3, openNow: 2, openings24h: 0, openingsTotal: 0,
  medianOpenSeconds7d: null, medianOpenSamples7d: 0,
  checks24h: 2880, uptime24h: 1, lastPollAt: new Date(NOW).toISOString(),
  openObservedAt: new Date(NOW - 300_000).toISOString(),
  trackingSince: "2026-11-01T00:00:00Z", alertsSentTotal: 0, alertsSent24h: 0,
  medianAlertSeconds7d: null, gotInTotal: 0,
};

describe("live metric states", () => {
  it("marks stale availability using the accepted snapshot, even when a held check is fresh", () => {
    render(<StatTiles stats={stats} now={NOW} pollSeconds={30} />);
    expect(screen.getByText("Open at last update")).toBeInTheDocument();
    expect(screen.queryByText("Open right now")).not.toBeInTheDocument();
    expect(screen.getByText("no timed closures yet")).toBeInTheDocument();
    expect(screen.queryByText(/Uptime/)).not.toBeInTheDocument();
  });

  it("does not claim zero open sections before the first accepted snapshot", () => {
    render(<StatTiles stats={{ ...stats, openNow: 0, openObservedAt: null }} now={NOW} pollSeconds={30} />);
    const tile = screen.getByText("Open right now").closest("div")!;
    expect(within(tile).getByText("—")).toBeInTheDocument();
  });
});

describe("tile set", () => {
  const labels = () => screen.getAllByRole("term").map((dt) => dt.textContent);
  const grid = () => screen.getByLabelText("Selected term statistics");

  it("shows five tiles before the first alert, so the headline tile spans two columns", () => {
    render(<StatTiles stats={stats} now={NOW} pollSeconds={30} />);
    expect(labels()).toEqual([
      "Open at last update", "Openings detected in 24 hours", "Median open duration",
      "Checks in 24 hours", "Sections tracked",
    ]);
    expect(grid()).toHaveAttribute("data-odd");
  });

  it("adds only Alerts sent once the bot has delivered an alert, filling the grid evenly", () => {
    render(<StatTiles stats={{ ...stats, alertsSentTotal: 12, medianAlertSeconds7d: 1.4, gotInTotal: 3 }} now={NOW} pollSeconds={30} />);
    expect(labels()).toHaveLength(6);
    expect(labels().at(-1)).toBe("Alerts sent");
    expect(screen.queryByText(/Check to DM|Got in|Seat data age/)).not.toBeInTheDocument();
    expect(grid()).not.toHaveAttribute("data-odd");
  });
});

describe("tile explanations", () => {
  const tile = (label: string) => screen.getByText(label).closest("div")!;

  it("gives every tile its own explanation, reachable by keyboard", () => {
    render(<StatTiles stats={{ ...stats, alertsSentTotal: 12 }} now={NOW} pollSeconds={30} />);
    const tiles = screen.getAllByRole("term").map((dt) => dt.closest("div")!);
    expect(tiles).toHaveLength(6);
    for (const t of tiles) {
      expect(t).toHaveAttribute("tabindex", "0");
      expect(t.querySelector(".tile-explain")?.textContent).not.toBe("");
    }
    expect(within(tile("Checks in 24 hours")).getByText(/one look at this term's open sections, every 30 seconds/)).toBeInTheDocument();
    expect(within(tile("Median open duration")).getByText(/no more than 90 seconds apart/)).toBeInTheDocument();
  });

  it("says the window is since tracking began while it is under a day", () => {
    const young = { ...stats, trackingSince: new Date(NOW - 3600_000).toISOString() };
    render(<StatTiles stats={young} now={NOW} pollSeconds={30} />);
    const openings = screen.getAllByRole("term")[1]!.closest("div")!;
    expect(within(openings).getByText(/between two checks, since tracking began/)).toBeInTheDocument();
  });

  it("hides an explanation on Escape until the tile loses focus", () => {
    render(<StatTiles stats={stats} now={NOW} pollSeconds={30} />);
    const checks = tile("Checks in 24 hours");
    checks.focus();
    fireEvent.keyDown(checks, { key: "Escape" });
    expect(checks).toHaveAttribute("data-dismissed");
    fireEvent.blur(checks);
    expect(checks).not.toHaveAttribute("data-dismissed");
  });

  it("hides a hovered explanation on Escape even without focus", () => {
    render(<StatTiles stats={stats} now={NOW} pollSeconds={30} />);
    const median = tile("Median open duration");
    fireEvent.mouseEnter(median);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(median).toHaveAttribute("data-dismissed");
    fireEvent.mouseLeave(median);
    expect(median).not.toHaveAttribute("data-dismissed");
  });
});
