import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "./App";
import { createQueryClient } from "./api/queryClient";
import type { Catalog, Contested, Events, HistorySummary, Insights, Meta, OpenSections, SectionHistory, Stats } from "./api/types";

const NOW = "2026-11-16T14:10:00Z";

const meta: Meta = {
  defaultTerm: "12027",
  pollSeconds: 30,
  rules: {
    changeGuardSeconds: 600,
    changeGuardMinimum: 10,
    changeGuardRatio: 0.02,
    watchLimit: 15,
    minAccountAgeDays: 7,
    catalogRefreshHours: 6,
    pollLogRetentionDays: 14,
  },
  terms: [
    { code: "12027", name: "Spring 2027", catalogs: [], lastPollAt: NOW, openCount: 1 },
    { code: "02027", name: "Winter 2027", catalogs: [], lastPollAt: NOW, openCount: 0 },
  ],
  pastTerms: [{ code: "92026", name: "Fall 2026", trackingSince: "2026-09-01T12:00:00Z" }],
};

const stats: Stats = {
  sectionsTracked: 15657,
  openNow: 15560,
  openings24h: 42,
  openingsTotal: 42,
  medianOpenSeconds7d: 240,
  medianOpenSamples7d: 12,
  openObservedAt: NOW,
  checks24h: 2880,
  uptime24h: 0.998,
  lastPollAt: NOW,
  trackingSince: "2026-11-16T09:10:00Z",
  alertsSentTotal: 128,
  alertsSent24h: 12,
  medianAlertSeconds7d: 1.4,
  gotInTotal: 9,
};

const events: Events = {
  term: "12027",
  events: [
    {
      kind: "opened",
      index: "25627",
      at: "2026-11-16T14:09:30Z",
      precise: true,
      campus: "NB",
      courseCode: "01:198:121",
      courseTitle: "INTRODUCTION TO COMPUTER SCIENCE",
      sectionNumber: "41",
    },
    {
      kind: "closed",
      index: "26181",
      at: "2026-11-16T14:05:00Z",
      precise: true,
      campus: "CM",
      courseCode: "50:014:340",
      courseTitle: "CIVIL RIGHTS MOVEMENT",
      sectionNumber: "01",
    },
    {
      kind: "closed",
      index: "26188",
      at: "2026-11-16T14:04:00Z",
      precise: true,
      campus: null,
      courseCode: null,
      courseTitle: null,
      sectionNumber: null,
    },
  ],
};

const catalog: Catalog = {
  meta: {
    term: "12027",
    termName: "Spring 2027",
    campus: "NB",
    generated: NOW,
    counts: { courses: 1, sections: 2, crossListed: 0, requiresSPN: 0 },
    coreCodes: { QQ: 1 },
  },
  courses: [
    {
      code: "01:198:121",
      title: "INTRODUCTION TO COMPUTER SCIENCE",
      subject: "198",
      subjectName: "Computer Science",
      school: "School of Arts and Sciences",
      schoolCode: "01",
      credits: 4,
      creditsText: "4.0 credits",
      level: "U",
      core: ["QQ"],
      synopsis: null,
      prereqs: "(01:198:120 INTRO PROGRAMMING )<em> OR </em>(01:640:112 PRECALC )",
      fee: null,
      notes: null,
      sections: ["25627", "25628"].map((index, i) => ({
        index,
        number: String(41 + i),
        instructors: ["AMIEL, DAVID"],
        meets: [{ days: "MW", start: "10:35", end: "11:30", mode: "LEC", where: "LSH B205", campus: "LIV" }],
        exam: null,
        spn: false,
        spnFrom: null,
        format: "in-person",
        honors: false,
        eligibility: null,
        openTo: null,
        comments: [],
        notes: null,
        crossListed: [],
        subtitle: null,
        campus: "NB",
        ...(i === 1 && {
          format: "hybrid" as const,
          honors: true,
          eligibility: "JUNIORS AND SENIORS",
          openTo: "MAJ: 198 (Computer Science)",
          comments: ["First 7 weeks"],
          spn: true,
          spnFrom: "Department staff",
          crossListed: ["30001"],
        }),
      })),
    },
  ],
};

const open: OpenSections = { term: "12027", observedAt: NOW, indexes: ["25627"] };
const history: HistorySummary = {
  term: "12027",
  generatedAt: NOW,
  sections: { "25628": { lastSeenOpen: "2026-11-16T13:10:00Z", openings7d: 2 } },
};
const section: SectionHistory = {
  term: "12027",
  index: "25628",
  courseCode: "01:198:121",
  courseTitle: "INTRODUCTION TO COMPUTER SCIENCE",
  sectionNumber: "42",
  instructors: "AMIEL, DAVID",
  campus: "NB",
  removedAt: null,
  openNow: false,
  openSince: null,
  lastOpenedAt: "2026-11-16T13:05:00Z",
  lastSeenOpenAt: "2026-11-16T13:10:00Z",
  openings7d: 2,
  openings30d: 5,
  medianOpenSeconds: 360,
  openingsByHour: Array.from({ length: 24 }, (_, hour) => (hour === 9 ? 3 : 0)),
  recent: [],
};

const gone = (shares: [number, number | null, number][]) =>
  shares.map(([seconds, share, samples]) => ({ seconds, share, samples }));

const summary = {
  openings: 0, medianOpenSeconds: null, openSecondsP25: null, openSecondsP75: null, timedClosures: 0,
  goneWithin: gone([[60, null, 0], [300, null, 0], [1800, null, 0]]),
};

function insightsFor(term: string, period: Insights["period"], finished = false): Insights {
  const grid = Array.from({ length: 7 }, () => Array<number>(24).fill(0));
  grid[1]![9] = 30; // Tuesday 9 AM
  grid[3]![14] = 10;
  return {
    term, period, finished, timezone: "America/New_York",
    asOf: finished ? "2026-09-01T16:00:00Z" : NOW,
    trackingSince: "2026-11-14T15:00:00Z",
    current: {
      ...summary, start: "2026-11-16T05:00:00Z", end: "2026-11-17T05:00:00Z", openings: 42,
      medianOpenSeconds: 300, openSecondsP25: 120, openSecondsP75: 1500, timedClosures: 20,
      goneWithin: gone([[60, 0.05, 40], [300, 0.5, 40], [1800, 0.8, 40]]),
    },
    previous: { ...summary, start: "2026-11-15T05:00:00Z", end: "2026-11-16T05:00:00Z", openings: 30 },
    overall: {
      ...summary, start: null, end: null, openings: 72, medianOpenSeconds: 1020, openSecondsP25: 120,
      openSecondsP75: 14940, timedClosures: 50, goneWithin: gone([[60, 0.04, 60], [300, 0.325, 60], [1800, 0.5, 60]]),
    },
    buckets: [
      { start: "2026-11-14T05:00:00Z", openings: 0, medianOpenSeconds: null, timedClosures: 0 },
      { start: "2026-11-15T05:00:00Z", openings: 30, medianOpenSeconds: 600, timedClosures: 30 },
      { start: "2026-11-16T05:00:00Z", openings: 42, medianOpenSeconds: 300, timedClosures: 20 },
    ],
    openingsByWeekdayHour: grid,
  };
}

const contestedRow = {
  index: "25628", courseCode: "01:198:121", courseTitle: "INTRODUCTION TO COMPUTER SCIENCE",
  sectionNumber: "42", campus: "NB" as const, openings: 12, medianOpenSeconds: 240, timedClosures: 10,
};

function contestedFor(url: string): Contested {
  const query = new URL(url, "http://test").searchParams;
  const subject = query.get("subject");
  const writing = { ...contestedRow, index: "10003", courseCode: "01:355:101", courseTitle: "COLLEGE WRITING", sectionNumber: "01", openings: 3, medianOpenSeconds: 45, timedClosures: 3 };
  const rows = subject === "355" ? [writing] : [contestedRow, writing];
  return {
    term: "12027", period: "day", span: query.get("span") === "period" ? "period" : "term",
    asOf: NOW, start: null, end: null, campus: null, subject,
    mostOpenings: rows,
    fastest: [...rows].reverse(),
    courses: [{ courseCode: "01:198:121", courseTitle: "INTRODUCTION TO COMPUTER SCIENCE", openings: 12, sections: 4, medianOpenSeconds: 240, timedClosures: 10 }],
    subjects: [{ code: "198", name: "Computer Science", openings: 12 }, { code: "355", name: "English: Writing", openings: 3 }],
    campuses: [{ code: "NB", openings: 15 }],
  };
}

let catalogBody: Catalog = catalog;
let openBody: OpenSections = open;

let requestedUrl = "";

const ROUTES: [RegExp, () => unknown][] = [
  [/\/api\/v1\/terms\/(12027|92026)\/insights\/contested/, () => contestedFor(requestedUrl)],
  [/\/api\/v1\/meta$/, () => meta],
  // All terms add up: Spring 2,880 plus Winter 2,879.
  [/\/api\/v1\/stats$/, () => ({ ...stats, checks24h: 5759 })],
  [/\/api\/v1\/terms\/12027\/stats$/, () => stats],
  [/\/api\/v1\/terms\/02027\/stats$/, () => ({ ...stats, sectionsTracked: 233, openNow: 206, openings24h: 7, openingsTotal: 8, medianOpenSeconds7d: 60, checks24h: 2879, alertsSentTotal: 0 })],
  [/\/api\/v1\/terms\/02027\/events/, () => ({ term: "02027", events: [{ ...events.events[0], courseTitle: "WINTER ONLY", at: "2026-11-10T14:09:30Z" }] })],
  [/\/api\/v1\/terms\/12027\/events/, () => events],
  [/\/api\/v1\/terms\/12027\/open$/, () => openBody],
  [/\/api\/v1\/terms\/12027\/history$/, () => history],
  [/\/api\/v1\/terms\/12027\/sections\/25628$/, () => section],
  [
    /\/api\/v1\/terms\/12027\/sections\/26188$/,
    () => ({ ...section, index: "26188", courseCode: null, courseTitle: null, sectionNumber: null, instructors: null, campus: null }),
  ],
  [
    /\/api\/v1\/terms\/12027\/sections\/25699$/,
    () => ({ ...section, index: "25699", sectionNumber: "90", removedAt: "2026-11-14T16:00:00Z", lastSeenOpenAt: "2026-11-13T15:00:00Z" }),
  ],
  [/\/api\/v1\/terms\/12027\/catalogs\/NB$/, () => catalogBody],
  [/\/api\/v1\/terms\/12027\/insights\?period=day$/, () => insightsFor("12027", "day")],
  [/\/api\/v1\/terms\/12027\/insights\?period=week$/, () => ({ ...insightsFor("12027", "week"), current: { ...insightsFor("12027", "week").current, openings: 99 } })],
  [/\/api\/v1\/terms\/92026\/insights\?period=day$/, () => insightsFor("92026", "day", true)],
];

function renderAt(path: string, client = createQueryClient()) {
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  catalogBody = catalog;
  openBody = open;
  sessionStorage.clear();
  vi.useFakeTimers({ toFake: ["Date"], now: Date.parse(NOW) });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      requestedUrl = url;
      const match = ROUTES.find(([pattern]) => pattern.test(url));
      return match
        ? new Response(JSON.stringify(match[1]()), { status: 200 })
        : new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    }),
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("live page", () => {
  it("shows selected-term stats, live status and the event feed", async () => {
    renderAt("/");
    expect(await screen.findByText("INTRODUCTION TO COMPUTER SCIENCE")).toBeInTheDocument();
    expect(screen.getByText("15,560")).toBeInTheDocument();
    expect(screen.queryByText("99.8%")).not.toBeInTheDocument();
    expect(screen.getByText("≈ 4 min")).toBeInTheDocument();
    expect(screen.getByText("2,880")).toBeInTheDocument();
    expect(screen.getByText(/target 2,880\/day/)).toBeInTheDocument();
    expect(screen.getByText(/12 completed intervals · last 7 days/)).toBeInTheDocument();
    // The bot's delivery count; alert speed and "I got in" stay off the Live page.
    expect(screen.getByText("128")).toBeInTheDocument();
    expect(screen.queryByText("1.4 s")).not.toBeInTheDocument();
    // Tracking began five hours ago, so the 24-hour tiles say so.
    expect(screen.getByText(/^Openings detected since Nov 16/)).toBeInTheDocument();
    const feed = within(screen.getByRole("region", { name: /Latest changes/ }));
    expect(feed.getByText("Opened")).toBeInTheDocument();
    expect(feed.getByText("30s ago")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Live · checked 0s ago");
    expect(screen.getByText(/^Spring 2027 only, all campuses including off-campus locations · 42 openings recorded since/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "25627" })).toHaveAttribute("href", "/search?q=25627&term=12027");
    expect(screen.getByRole("link", { name: "Join the Discord" })).toHaveAttribute(
      "href",
      "https://discord.gg/7cuCT2jJR6",
    );
  });

  it("switches metrics and the feed together without mixing semesters", async () => {
    const user = userEvent.setup();
    renderAt("/");
    expect(await screen.findByText("15,560")).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "Term" }), "02027");
    expect(await screen.findByText("206")).toBeInTheDocument();
    expect(screen.queryByText("15,560")).not.toBeInTheDocument();
    expect(screen.getByText("233")).toBeInTheDocument();
    expect(screen.getByText("2,879")).toBeInTheDocument();
    const feed = within(screen.getByRole("region", { name: "Latest changes · Winter 2027" }));
    expect(await feed.findByText("WINTER ONLY")).toBeInTheDocument();
    expect(feed.queryByText("INTRODUCTION TO COMPUTER SCIENCE")).not.toBeInTheDocument();
    expect(feed.getByRole("link", { name: "25627" })).toHaveAttribute("href", "/search?q=25627&term=02027");
    expect(feed.getByText(/Nov 10/)).toHaveTextContent("Nov 10, 9:09 AM EST");
    // Searching without typing must also preserve Winter.
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByRole("combobox", { name: "Term" })).toHaveValue("02027");
  });

  it("reports stats errors instead of leaving unexplained loading tiles", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      if (url.endsWith("/12027/stats")) return new Response("{}", { status: 404 });
      const match = ROUTES.find(([pattern]) => pattern.test(url));
      return new Response(JSON.stringify(match?.[1]() ?? {}));
    }));
    renderAt("/");
    expect(await screen.findByText(/Figures are unavailable/)).toBeInTheDocument();
    expect(screen.queryByText("15,560")).not.toBeInTheDocument();
  });
});

describe("how it works page", () => {
  it("leads with what students need: how often seats open and how fast they go", async () => {
    renderAt("/how-it-works");
    const opened = (await screen.findByText("times a full section opened in Spring 2027")).parentElement!;
    await waitFor(() => expect(opened).toHaveTextContent("42"));
    expect(await screen.findByText("32.5%")).toBeInTheDocument();
    expect(screen.getByText("between checks").parentElement).toHaveTextContent("30 s");
    expect(screen.getByText("from a check to your DM").parentElement).toHaveTextContent("1.4 s");
  });

  it("scopes the overview's figures to the selected term", async () => {
    renderAt("/how-it-works?term=02027");
    const opened = (await screen.findByText("times a full section opened in Winter 2027")).parentElement!;
    await waitFor(() => expect(opened).toHaveTextContent("8"));
  });

  it("proves the problem with the term's most-opened section, linked to its history", async () => {
    renderAt("/how-it-works");
    const example = await screen.findByRole("complementary", { name: "A real section" });
    expect(example).toHaveTextContent("01:198:121 Introduction To Computer Science, section 42 opened 12 times");
    expect(example).toHaveTextContent("a median of 4 min");
    expect(within(example).getByRole("link", { name: "See its history" })).toHaveAttribute("href", "/search?q=25628");
  });

  it("says when to use the bot, Search and Insights", async () => {
    renderAt("/how-it-works");
    expect(await screen.findByRole("link", { name: /Search Use it when: You are choosing/ })).toHaveAttribute("href", "/search");
    expect(screen.getByRole("link", { name: /Insights Use it when: You want the bigger picture/ })).toHaveAttribute("href", "/insights");
    expect(screen.getByText(/up to 15 sections a term/)).toBeInTheDocument();
  });

  it("walks through the alert journey with the service's own limits", async () => {
    renderAt("/how-it-works");
    const journey = await screen.findByRole("figure", { name: "From a full section to your seat" });
    expect(within(journey).getAllByRole("heading", { level: 3 })).toHaveLength(6);
    expect(journey).toHaveTextContent("Up to 15 sections per term");
    expect(journey).toHaveTextContent("Held for 10 min");
  });

  it("tells where RU SnipeZ came from, then and now", async () => {
    renderAt("/how-it-works");
    expect(await screen.findByRole("heading", { name: "How it started" })).toBeInTheDocument();
    expect(screen.getByText("A Discord bot for one student community.")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Then and now" });
    const covered = within(table).getByRole("row", { name: /Sections covered/ });
    expect(covered).toHaveTextContent("7,224, New Brunswick undergraduate only");
    await waitFor(() => expect(covered).toHaveTextContent("15,657, all three campuses"));
  });

  it("keeps the glossary folded unless a link asks for it", async () => {
    renderAt("/how-it-works");
    expect(await screen.findByText("Glossary")).toBeInTheDocument();
    expect(document.getElementById("glossary")).not.toHaveAttribute("open");
  });

  it("opens the glossary for links to #glossary", async () => {
    renderAt("/how-it-works#glossary");
    await waitFor(() => expect(document.getElementById("glossary")).toHaveAttribute("open"));
  });

  it("quotes the running service's settings, not copies typed into the page", async () => {
    const tuned = {
      ...meta,
      pollSeconds: 45,
      rules: { ...meta.rules, changeGuardSeconds: 900, watchLimit: 12, minAccountAgeDays: 3, pollLogRetentionDays: 21 },
    };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      const match = /\/api\/v1\/meta$/.test(url) ? tuned : ROUTES.find(([pattern]) => pattern.test(url))?.[1]();
      return new Response(JSON.stringify(match ?? {}), { status: match ? 200 : 404 });
    }));
    renderAt("/how-it-works?view=engineering");
    expect(await screen.findByText("change guard hold")).toBeInTheDocument();
    const page = document.body;
    expect(screen.getByText("change guard hold").parentElement).toHaveTextContent("15 min");
    expect(page).toHaveTextContent("12 sections per person per term");
    expect(page).toHaveTextContent("under 3 days old");
    expect(page).toHaveTextContent("Kept 21 days");
    expect(page).toHaveTextContent("every 45 s, per active term");
    expect(page).not.toHaveTextContent(/10 min|15 sections|7 days old|Kept 14 days|every 30 s/);
  });

  it("opens Engineering with a jump list to every section", async () => {
    renderAt("/how-it-works?view=engineering");
    const toc = await screen.findByRole("navigation", { name: "On this page" });
    const links = within(toc).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([
      "Design decisions", "Detecting an opening", "The stale-list guard", "Delivering alerts", "The Discord bot",
      "Staying up", "Data and history", "Search", "API", "Stack and testing",
    ]);
    for (const link of links) {
      const id = link.getAttribute("href")!.slice(1);
      expect(document.getElementById(id)).toHaveTextContent(link.textContent!);
    }
  });

  it("tells the stale-list incidents honestly, and why each design choice was made", async () => {
    renderAt("/how-it-works?view=engineering");
    expect(await screen.findByText("Two got through.")).toBeInTheDocument();
    const decisions = screen.getByRole("table", { name: "Design decisions" });
    expect(within(decisions).getByRole("columnheader", { name: "What it costs" })).toBeInTheDocument();
    expect(within(decisions).getByRole("rowheader", { name: "Wait 10 min before trusting a mass change" })).toBeInTheDocument();
    await waitFor(() => expect(document.body).toHaveTextContent("99.8% of minutes had a successful check"));
  });

  it("states the change guard's current 10 minute wait", async () => {
    renderAt("/how-it-works?view=engineering");
    expect(await screen.findByText("change guard hold")).toBeInTheDocument();
    expect(screen.getByText("change guard hold").parentElement).toHaveTextContent("10 min");
    expect(document.body).not.toHaveTextContent(/120 s/);
    expect(document.body).not.toHaveTextContent(/none has ever been applied/);
  });
});

describe("sections Rutgers has not listed", () => {
  it("are labeled in the feed, and feed links open the section's own campus", async () => {
    renderAt("/");
    const feed = within(await screen.findByRole("region", { name: /Latest changes/ }));
    expect(await feed.findByText("Not in Rutgers' public schedule yet")).toBeInTheDocument();
    expect(feed.getByRole("link", { name: "26181" })).toHaveAttribute(
      "href",
      "/search?q=26181&term=12027&campus=CM",
    );
  });

  it("explain themselves when searched by index", async () => {
    renderAt("/search?q=26188");
    expect(await screen.findByText("Index 26188 is not in Rutgers' public schedule")).toBeInTheDocument();
    expect(screen.getByText(/Rutgers marks new sections open before listing them/)).toBeInTheDocument();
  });

  it("say when Rutgers dropped a section, instead of pointing back to its own campus", async () => {
    renderAt("/search?q=25699");
    expect(await screen.findByText("Index 25699 is no longer in Rutgers' public schedule")).toBeInTheDocument();
    expect(screen.getByText(/It was 01:198:121 INTRODUCTION TO COMPUTER SCIENCE, section 90\. Rutgers dropped it/)).toBeInTheDocument();
    expect(screen.getByText(/last seen open Nov 13/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Show it on that campus" })).not.toBeInTheDocument();
  });
});

describe("search page", () => {
  it("shows live status and last-seen history for each section", async () => {
    renderAt("/search?q=computer");
    expect(await screen.findByText("1 course · 2 sections · 1 open")).toBeInTheDocument();
    const [first, second] = screen.getAllByRole("button", { name: /Sec 4/ });
    expect(within(first!).getByText("Open")).toBeInTheDocument();
    expect(within(first!).getByText("Open now")).toBeInTheDocument();
    expect(within(second!).getByText("Closed")).toBeInTheDocument();
    expect(within(second!).getByText("Seen open 1h ago")).toBeInTheDocument();
  });

  it("expands a section into its history", async () => {
    const user = userEvent.setup();
    renderAt("/search");
    await user.click(await screen.findByRole("button", { name: /Sec 42/ }));
    expect(await screen.findByText("2 in the last 7 days · 5 in 30 days")).toBeInTheDocument();
    expect(screen.getByText("6 min (median)")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Most openings around 9 AM Eastern" })).toBeInTheDocument();
    expect(screen.getByText("(01:198:120 INTRO PROGRAMMING ) OR (01:640:112 PRECALC )")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open in WebReg" })).toHaveAttribute(
      "href",
      expect.stringContaining("indexList=25628"),
    );

  });

  it("applies filters from the URL", async () => {
    renderAt("/search?open=1");
    expect(await screen.findByText("1 course · 1 section · 1 open")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open now" })).toHaveAttribute("aria-pressed", "true");
  });

  it("reports when nothing matches", async () => {
    renderAt("/search?q=zzzz");
    expect(await screen.findByText("No sections match. Try fewer words or remove a filter.")).toBeInTheDocument();
  });
});

describe("search filters and details", () => {
  it("shows every detail Rutgers gives for a section", async () => {
    const user = userEvent.setup();
    renderAt("/search");
    const row = await screen.findByRole("button", { name: /Sec 42/ });
    for (const badge of ["Hybrid", "Honors", "Restricted", "SPN", "XL"]) {
      expect(within(row).getByText(badge)).toBeInTheDocument();
    }
    await user.click(row);
    expect(await screen.findByText("Hybrid: some meetings online")).toBeInTheDocument();
    expect(screen.getByText("Juniors And Seniors")).toBeInTheDocument();
    expect(screen.getByText("MAJ: 198 (Computer Science)")).toBeInTheDocument();
    expect(screen.getByText("Needed to register; issued by department staff.")).toBeInTheDocument();
    expect(screen.getByText("First 7 weeks")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "30001" })).toHaveAttribute("href", "/search?q=30001&term=12027");
  });

  it("opens more filters, applies them from the URL and removes them as chips", async () => {
    const user = userEvent.setup();
    renderAt("/search?format=hybrid&honors=1");
    expect(await screen.findByText("1 course · 1 section · 0 open")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Filters · 2" })).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("combobox", { name: "Format" })).toHaveValue("hybrid");
    expect(screen.getByRole("checkbox", { name: "Honors sections only" })).toBeChecked();

    await user.click(screen.getByRole("button", { name: "Remove Hybrid" }));
    expect(screen.getByRole("button", { name: "Filters · 1" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear all" }));
    expect(await screen.findByText("1 course · 2 sections · 1 open")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Remove / })).not.toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox", { name: "Level" }), "G");
    expect(await screen.findByText("No sections match. Try fewer words or remove a filter.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove Graduate" })).toBeInTheDocument();
  });

  it("lists departments from the catalog", async () => {
    const user = userEvent.setup();
    renderAt("/search");
    await user.click(await screen.findByRole("button", { name: "Filters" }));
    expect(screen.getByRole("option", { name: "Computer Science (198)" })).toBeInTheDocument();
  });
});

describe("search results", () => {
  function manyCourses(count: number): Catalog {
    const [base] = catalog.courses;
    return {
      ...catalog,
      courses: Array.from({ length: count }, (_, i) => ({
        ...base!,
        code: `01:198:${String(100 + i)}`,
        title: `COURSE ${i}`,
        sections: base!.sections.map((section, j) => ({ ...section, index: String(30000 + i * 10 + j) })),
      })),
    };
  }

  it("collapses courses into summaries and pages through them", async () => {
    catalogBody = manyCourses(45);
    const user = userEvent.setup();
    renderAt("/search");
    expect(await screen.findByText("45 courses · 90 sections · 0 open")).toBeInTheDocument();
    const first = screen.getByRole("button", { name: /COURSE 0\b/ });
    expect(first).toHaveAttribute("aria-expanded", "false");
    expect(within(first).getByText("2 sections")).toBeInTheDocument();
    expect(screen.queryByText("Sec 41")).not.toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(20);

    await user.click(first);
    expect(first).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByText("Sec 41")).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Page 3" }));
    expect(screen.getAllByRole("article")).toHaveLength(5);
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Page 3" })).toHaveAttribute("aria-current", "page");
  });

  it("opens the course and highlights the section for an index search", async () => {
    catalogBody = manyCourses(45);
    renderAt("/search?q=30121");
    const course = await screen.findByRole("button", { name: /COURSE 12\b/ });
    expect(course).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("30121").closest("li")).toHaveAttribute("data-highlight", "true");
  });
});

describe("discord preview", () => {
  const panel = () => screen.getByRole("complementary", { name: "Discord preview" });
  const thread = () => within(panel()).getByRole("list", { name: "Conversation with RU SnipeZ" });
  const snipeList = () => within(panel()).getByRole("region", { name: "Snipe list" });

  async function command(user: ReturnType<typeof userEvent.setup>, text: string) {
    await user.type(within(panel()).getByRole("textbox", { name: "Command" }), `${text}{Enter}`);
  }

  it("snipes a section from the search results", async () => {
    const user = userEvent.setup();
    renderAt("/search");
    await user.click(await screen.findByRole("button", { name: /Sec 42/ }));
    await user.click(screen.getByRole("button", { name: "Snipe this section" }));

    expect(within(thread()).getByText("/snipe 25628")).toBeInTheDocument();
    expect(within(thread()).getByText("Now watching INTRODUCTION TO COMPUTER SCIENCE")).toBeInTheDocument();
    expect(within(thread()).getByText(/You will get a DM the moment it opens · 1\/15 watches/)).toBeInTheDocument();
    // Seen open at 13:10, an hour before NOW.
    expect(await within(thread()).findByText("1h ago")).toBeInTheDocument();
    expect(within(snipeList()).getByText("Sec 42 · 25628 · Closed")).toBeInTheDocument();
    expect(within(screen.getByRole("button", { name: /Sec 42/ })).getByText("Watching")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Watching · run /snipe again" }));
    expect(within(thread()).getByText("You are already watching 25628.")).toBeInTheDocument();

    await command(user, "/check");
    expect(await within(thread()).findByText(/Closed · last open 1h ago/)).toBeInTheDocument();
  });

  it("answers every typed command", async () => {
    const user = userEvent.setup();
    renderAt("/search");
    await screen.findByText("1 course · 2 sections · 1 open");

    await command(user, "/snipe 25627");
    expect(await within(thread()).findByText("INTRODUCTION TO COMPUTER SCIENCE is open right now")).toBeInTheDocument();
    expect(within(thread()).getByRole("link", { name: "Register" })).toHaveAttribute(
      "href",
      expect.stringContaining("indexList=25627"),
    );

    await command(user, "/check");
    expect(await within(thread()).findByText("Your snipe list (1/15)")).toBeInTheDocument();

    await command(user, "/lastopen 25628");
    expect(await within(thread()).findByText("6 min")).toBeInTheDocument();

    await command(user, "/course 01:198:121");
    expect(await within(thread()).findByText("Spring 2027 · NB · 1 of 2 open")).toBeInTheDocument();

    await command(user, "/status");
    expect(await within(thread()).findByText("RU SnipeZ is checking Rutgers every 30 seconds")).toBeInTheDocument();

    await command(user, "/help");
    expect(within(thread()).getByText("RU SnipeZ commands")).toBeInTheDocument();

    await command(user, "/remove 25627");
    expect(within(thread()).getByText("Stopped watching 25627")).toBeInTheDocument();
    expect(within(snipeList()).getByText(/Open a section and choose Snipe/)).toBeInTheDocument();

    await command(user, "/snipe 99999");
    expect(await within(thread()).findByText("Could not find index 99999 in Spring 2027.")).toBeInTheDocument();

    await command(user, "/frobnicate");
    expect(within(thread()).getByText("Unknown command /frobnicate. Try /help.")).toBeInTheDocument();
  });

  it("asks before clearing the list", async () => {
    const user = userEvent.setup();
    renderAt("/search");
    await screen.findByText("1 course · 2 sections · 1 open");
    await command(user, "/snipe 25627");
    await command(user, "/snipe 25628");
    expect(await within(snipeList()).findByText("2/15")).toBeInTheDocument();
    await user.click(within(panel()).getByRole("button", { name: "/clear" }));
    expect(await within(thread()).findByText("Stop watching all 2 sections?")).toBeInTheDocument();
    await user.click(within(thread()).getByRole("button", { name: "Clear all" }));
    expect(within(thread()).getByText("Cleared 2 sections.")).toBeInTheDocument();
    expect(within(snipeList()).getByText("0/15")).toBeInTheDocument();
  });

  it("sends the alert DM when a watched section opens, and its buttons work", async () => {
    const user = userEvent.setup();
    const client = createQueryClient();
    renderAt("/search", client);
    await screen.findByText("1 course · 2 sections · 1 open");
    await command(user, "/snipe 25628");
    expect(await within(snipeList()).findByText("Sec 42 · 25628 · Closed")).toBeInTheDocument();

    openBody = { ...open, indexes: ["25627", "25628"] };
    await client.invalidateQueries({ queryKey: ["open"] });
    expect(await within(thread()).findByText("Direct message")).toBeInTheDocument();
    expect(within(thread()).getByText("INTRODUCTION TO COMPUTER SCIENCE is open")).toBeInTheDocument();

    await user.click(within(thread()).getByRole("button", { name: "I got in" }));
    expect(
      within(thread()).getByText("Nice. Removed it and its cross-listed sections from your list."),
    ).toBeInTheDocument();
    expect(within(thread()).getByRole("button", { name: "Snooze 1h" })).toBeDisabled();
    expect(within(snipeList()).getByText("0/15")).toBeInTheDocument();
  });

  it("keeps the list across a reload of the same tab", async () => {
    const user = userEvent.setup();
    const first = renderAt("/search");
    await screen.findByText("1 course · 2 sections · 1 open");
    await command(user, "/snipe 25627");
    expect(await within(snipeList()).findByText("Sec 41 · 25627 · Open")).toBeInTheDocument();
    first.unmount();

    const second = renderAt("/search");
    expect(await within(snipeList()).findByText("Sec 41 · 25627 · Open")).toBeInTheDocument();
    expect(within(thread()).getByText("/snipe 25627")).toBeInTheDocument();
    second.unmount();

    // Closing the tab clears sessionStorage; a new visit starts empty.
    sessionStorage.clear();
    renderAt("/search");
    expect(await within(snipeList()).findByText("0/15")).toBeInTheDocument();
  });

  it("can be hidden on wide screens, remembers that, and comes back", async () => {
    vi.stubGlobal("matchMedia", (query: string) => ({ matches: query === "(min-width: 1100px)" }));
    const layout = () => screen.getByRole("search").closest(".search-layout");
    const user = userEvent.setup();
    try {
      const first = renderAt("/search");
      await screen.findByText("1 course · 2 sections · 1 open");
      expect(layout()).not.toHaveAttribute("data-preview");

      await user.click(within(panel()).getByRole("button", { name: "Hide" }));
      expect(layout()).toHaveAttribute("data-preview", "hidden");
      expect(panel()).toHaveAttribute("data-hidden");
      first.unmount();

      // The choice outlives the tab, unlike the demo itself.
      sessionStorage.clear();
      const second = renderAt("/search");
      await screen.findByText("1 course · 2 sections · 1 open");
      expect(layout()).toHaveAttribute("data-preview", "hidden");
      await user.click(screen.getByRole("button", { name: "Show the Discord preview" }));
      expect(layout()).not.toHaveAttribute("data-preview");
      second.unmount();

      // Sniping answers in the preview, so it brings the preview back too.
      localStorage.setItem("rusnipez.discord-preview.hidden", "1");
      renderAt("/search");
      await user.click(await screen.findByRole("button", { name: /Sec 42/ }));
      await user.click(screen.getByRole("button", { name: "Snipe this section" }));
      expect(layout()).not.toHaveAttribute("data-preview");
    } finally {
      localStorage.clear();
    }
  });
});

describe("insights page", () => {
  it("shows the selected period, the charts and an honest in-progress comparison", async () => {
    renderAt("/insights");
    expect(await screen.findByRole("heading", { name: "Insights · Spring 2027" })).toBeInTheDocument();
    const tiles = within(await screen.findByLabelText("Selected period statistics"));
    expect(tiles.getByText("Openings today")).toBeInTheDocument();
    expect(tiles.getByText("42")).toBeInTheDocument();
    // Today is not over, so no percentage against a whole day.
    expect(tiles.getByText("so far · 30 yesterday")).toBeInTheDocument();
    expect(tiles.getByText("≈ 5 min")).toBeInTheDocument();
    expect(tiles.getByText("50.0%")).toBeInTheDocument();

    expect(screen.getByRole("heading", { name: "Openings by day" })).toBeInTheDocument();
    expect(screen.getByText("Nov 16", { selector: ".chart-readout strong" })).toBeInTheDocument(); // the latest day
    expect(screen.getByText("Gone within 30 minutes")).toBeInTheDocument();
    expect(screen.getByText("50.0%", { selector: ".meter-value" })).toBeInTheDocument();
    expect(screen.getByText(/Busiest day:/)).toHaveTextContent("Busiest day: Tue (75.0%). Busiest hour: 9 AM (75.0%).");
  });

  it("switches to weekly figures and keeps the period in the URL", async () => {
    const user = userEvent.setup();
    renderAt("/insights");
    await screen.findByText("Openings today");
    await user.click(screen.getByRole("tab", { name: "Week" }));
    expect(await screen.findByText("Openings this week")).toBeInTheDocument();
    expect(screen.getByText("99")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Week" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("heading", { name: "Openings by week" })).toBeInTheDocument();
  });

  it("moves through the bars with the arrow keys", async () => {
    const user = userEvent.setup();
    renderAt("/insights");
    const chart = await screen.findByRole("img", { name: /Openings per day/ });
    chart.focus();
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByText("Nov 15", { selector: ".chart-readout strong" })).toBeInTheDocument();
    expect(screen.getByText("median open ≈ 10 min")).toBeInTheDocument();
  });

  it("offers past terms only on the insights page, without a live status", async () => {
    renderAt("/insights?term=92026");
    expect(await screen.findByRole("heading", { name: "Insights · Fall 2026" })).toBeInTheDocument();
    expect(await screen.findByRole("note")).toHaveTextContent("Fall 2026 is no longer being checked");
    expect(screen.getByText("Openings last day tracked")).toBeInTheDocument();
    expect(screen.getByText("+40% vs the day before (30)")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Past terms" })).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "" })).toBeNull();
    expect(screen.queryByText(/checked .* ago/)).not.toBeInTheDocument();
  });

  it("ranks contested sections and courses with campus and department filters", async () => {
    const user = userEvent.setup();
    renderAt("/insights");
    const panel = within((await screen.findByRole("heading", { name: "Most contested" })).closest("section")!);
    const first = await panel.findByRole("link", { name: "Introduction To Computer Science" });
    expect(first).toHaveAttribute("href", "/search?q=25628");
    expect(panel.getByText("01:198:121 · Section 42 · Index 25628 · New Brunswick")).toBeInTheDocument();

    await user.selectOptions(panel.getByRole("combobox", { name: "Department" }), "355");
    expect(await panel.findByRole("link", { name: "College Writing" })).toBeInTheDocument();
    expect(panel.queryByRole("link", { name: "Introduction To Computer Science" })).not.toBeInTheDocument();
    expect(requestedUrl).toContain("subject=355");

    await user.click(panel.getByRole("tab", { name: "Courses" }));
    expect(panel.getByText("4 sections opened", { exact: false })).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Today" }));
    expect(panel.getByRole("button", { name: "Today" })).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(requestedUrl).toContain("span=period"));
  });

  it("is linked from the live page and the nav", async () => {
    renderAt("/?term=92026");
    // A past term means nothing to the live page; it falls back to the default.
    expect(await screen.findByRole("heading", { name: "Latest changes · Spring 2027" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Past terms" })).not.toBeInTheDocument();
    expect(await screen.findByRole("link", { name: /See insights by day, week and month/ })).toHaveAttribute("href", "/insights");
    expect(screen.getByRole("link", { name: "Insights" })).toHaveAttribute("href", "/insights?term=92026");
  });
});

describe("routing", () => {
  it("renders a not-found page for unknown paths", async () => {
    renderAt("/nope");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  });

  it("falls back to the default term for an unknown term parameter", async () => {
    renderAt("/?term=99999");
    expect(await screen.findByRole("heading", { name: "Latest changes · Spring 2027" })).toBeInTheDocument();
  });
});
