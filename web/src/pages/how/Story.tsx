import { formatCount } from "../../lib/format";

/**
 * Where RU SnipeZ came from. Every fact here is from legacy/v1/README.md, the
 * git history or CHANGELOG.md; nothing is estimated.
 */
const MILESTONES = [
  {
    when: "2023",
    title: "A Discord bot for one student community",
    text: "The first RU SnipeZ: /snipe an index, get a DM with a WebReg link the moment it opens. It found courses by scraping 15 school pages with Selenium, about 150 seconds a run, and covered New Brunswick undergraduate courses only.",
  },
  {
    when: "2024",
    title: "In use through 2024, and a lesson in data",
    text: "Its \"last opened\" history had no term column, and Rutgers reuses index numbers between terms, so every new term quietly mixed one course's history into another's. 3,059 of its Spring 2025 indexes turned up in Fall 2026 on different courses. That is why history is kept per term today.",
  },
  {
    when: "Sep 2026",
    title: "Version 2: Rutgers' own data",
    text: "The scraper gave way to the Schedule of Classes JSON API: one request per campus, about a second, and 16,371 sections across all three campuses instead of 7,224.",
  },
  {
    when: "22 Oct 2026",
    title: "Version 3 goes live",
    text: "One always-on service with a PostgreSQL history of every opening, the stale-list guard and a live website. The Discord bot moved onto it two days later.",
  },
  {
    when: "28 Nov 2026",
    title: "rusnipez.com",
    text: "The website moved to its own address.",
  },
  {
    when: "7 Dec 2026",
    title: "Insights",
    text: "Every opening since tracking began, by day, week and month, for this term and every past one.",
  },
] as const;

export function Story({ sections, pollSeconds }: { sections: number | undefined; pollSeconds: number }) {
  return (
    <>
      <ol className="incident story">
        {MILESTONES.map(({ when, title, text }) => (
          <li key={when}>
            <time>{when}</time>
            <div>
              <strong>{title}.</strong> {text}
            </div>
          </li>
        ))}
      </ol>
      <div className="wide-table">
        <table aria-label="Then and now">
          <thead>
            <tr>
              <th scope="col" />
              <th scope="col">2023</th>
              <th scope="col">Today</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Course data</th>
              <td>Selenium scraping 15 school pages, about 150 s a run</td>
              <td>One JSON request per campus</td>
            </tr>
            <tr>
              <th scope="row">Sections covered</th>
              <td>7,224, New Brunswick undergraduate only</td>
              <td>{sections != null ? formatCount(sections) : "Every section"}, all three campuses and off-campus sites</td>
            </tr>
            <tr>
              <th scope="row">Checking</th>
              <td>Every second, though Rutgers caches its list for 30</td>
              <td>Every {pollSeconds} seconds, one request per term for everyone</td>
            </tr>
            <tr>
              <th scope="row">History</th>
              <td>One CSV, corrupted at every new term</td>
              <td>Every opening, per term, with the window it happened in</td>
            </tr>
            <tr>
              <th scope="row">Tests</th>
              <td>None</td>
              <td>pytest against a real database, Vitest, CI on every change</td>
            </tr>
          </tbody>
        </table>
      </div>
    </>
  );
}
