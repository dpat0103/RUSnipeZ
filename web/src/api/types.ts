// Mirrors src/rusnipez/api/schemas.py and the catalog payload from
// src/rusnipez/catalog/build.py. Timestamps are ISO 8601 strings in UTC.

export type Campus = "NB" | "NK" | "CM" | "OC";

export interface CatalogInfo {
  campus: Campus;
  courses: number;
  sections: number;
  generatedAt: string;
}

export interface TermInfo {
  code: string;
  name: string | null;
  catalogs: CatalogInfo[];
  lastPollAt: string | null;
  openCount: number;
}

export interface PastTerm {
  code: string;
  name: string | null;
  trackingSince: string;
}

/** Service settings the website quotes, so its explanations never drift from the code. */
export interface Rules {
  changeGuardSeconds: number;
  changeGuardMinimum: number;
  changeGuardRatio: number;
  watchLimit: number;
  minAccountAgeDays: number;
  catalogRefreshHours: number;
  pollLogRetentionDays: number;
}

export interface Meta {
  defaultTerm: string;
  pollSeconds: number;
  rules: Rules;
  terms: TermInfo[];
  /** Terms no longer checked, newest first. Only the Insights page shows them. */
  pastTerms: PastTerm[];
}

export interface Stats {
  sectionsTracked: number;
  openNow: number;
  openings24h: number;
  openingsTotal: number;
  medianOpenSeconds7d: number | null;
  medianOpenSamples7d: number;
  /** Last applied observation; held checks do not refresh seat availability. */
  openObservedAt: string | null;
  checks24h: number;
  uptime24h: number | null;
  lastPollAt: string | null;
  trackingSince: string | null;
  alertsSentTotal: number;
  alertsSent24h: number;
  /** Seconds from the check that saw a seat open to the alert being delivered. */
  medianAlertSeconds7d: number | null;
  gotInTotal: number;
}

export type InsightPeriod = "day" | "week" | "month";

export interface GoneWithin {
  seconds: number;
  /** Share of precisely timed openings gone within `seconds`, of `samples` whose outcome is known. */
  share: number | null;
  samples: number;
}

export interface PeriodSummary {
  /** Bounds of the Eastern day, week or month; null for the whole term. */
  start: string | null;
  end: string | null;
  openings: number;
  medianOpenSeconds: number | null;
  openSecondsP25: number | null;
  openSecondsP75: number | null;
  timedClosures: number;
  goneWithin: GoneWithin[];
}

export interface InsightBucket {
  start: string;
  openings: number;
  medianOpenSeconds: number | null;
  timedClosures: number;
}

export interface Insights {
  term: string;
  period: InsightPeriod;
  timezone: string;
  /** The term's last successful check; for a finished term, when tracking stopped. */
  asOf: string;
  trackingSince: string | null;
  finished: boolean;
  current: PeriodSummary;
  previous: PeriodSummary | null;
  overall: PeriodSummary;
  buckets: InsightBucket[];
  /** Seven rows, Monday first, of 24 Eastern hours. */
  openingsByWeekdayHour: number[][];
}

export interface ContestedSection {
  index: string;
  courseCode: string;
  courseTitle: string;
  sectionNumber: string;
  campus: Campus;
  openings: number;
  medianOpenSeconds: number | null;
  timedClosures: number;
}

export interface ContestedCourse {
  courseCode: string;
  courseTitle: string;
  openings: number;
  /** Distinct sections of the course that opened. */
  sections: number;
  medianOpenSeconds: number | null;
  timedClosures: number;
}

export type ContestedSpan = "period" | "term";

export interface Contested {
  term: string;
  period: InsightPeriod;
  span: ContestedSpan;
  asOf: string;
  start: string | null;
  end: string | null;
  campus: Campus | null;
  subject: string | null;
  mostOpenings: ContestedSection[];
  /** Lowest median open time, among sections with at least three timed closures. */
  fastest: ContestedSection[];
  courses: ContestedCourse[];
  subjects: { code: string; name: string | null; openings: number }[];
  campuses: { code: Campus; openings: number }[];
}

export interface OpenSections {
  term: string;
  observedAt: string | null;
  indexes: string[];
}

export interface SeatEvent {
  kind: "opened" | "closed";
  index: string;
  at: string;
  precise: boolean;
  campus: Campus | null;
  courseCode: string | null;
  courseTitle: string | null;
  sectionNumber: string | null;
}

export interface Events {
  term: string;
  events: SeatEvent[];
}

export interface HistorySummary {
  term: string;
  generatedAt: string;
  sections: Record<string, { lastSeenOpen: string; openings7d: number }>;
}

export interface PastOpening {
  openedAt: string;
  closedAt: string | null;
  openedPrecise: boolean;
}

export interface SectionHistory {
  term: string;
  index: string;
  courseCode: string | null;
  courseTitle: string | null;
  sectionNumber: string | null;
  instructors: string | null;
  campus: Campus | null;
  /** When Rutgers stopped listing the section (noticed at the next catalog check); null while listed. */
  removedAt: string | null;
  openNow: boolean;
  openSince: string | null;
  lastOpenedAt: string | null;
  lastSeenOpenAt: string | null;
  openings7d: number;
  openings30d: number;
  medianOpenSeconds: number | null;
  openingsByHour: number[];
  recent: PastOpening[];
}

export interface Meeting {
  days: string;
  start: string | null;
  end: string | null;
  mode: string;
  where: string;
  campus: string;
}

export type SectionFormat = "in-person" | "hybrid" | "online";

export interface CatalogSection {
  index: string;
  number: string;
  instructors: string[];
  meets: Meeting[];
  exam: string | null;
  spn: boolean;
  /** Who issues special permission numbers, such as "Department staff". */
  spnFrom: string | null;
  crossListed: string[];
  subtitle: string | null;
  campus: string;
  /**
   * Rutgers location codes, such as "2" for Busch (see SECTION_LOCATION_NAMES).
   * Empty for online and unplaced sections; missing from catalogs built before it existed.
   */
  locations?: string[];
  format: SectionFormat;
  honors: boolean;
  /** Class-year restriction, such as "JUNIORS AND SENIORS". */
  eligibility: string | null;
  /** Major or minor restriction, such as "MAJ: 198 (Computer Science)". */
  openTo: string | null;
  comments: string[];
  notes: string | null;
}

export interface CatalogCourse {
  code: string;
  title: string;
  subject: string;
  subjectName: string;
  school: string;
  schoolCode: string;
  credits: number | null;
  creditsText: string | null;
  level: string;
  core: string[];
  synopsis: string | null;
  prereqs: string | null;
  fee: number | null;
  notes: string | null;
  sections: CatalogSection[];
}

export interface Catalog {
  meta: {
    term: string;
    termName: string;
    campus: Campus;
    generated: string;
    counts: { courses: number; sections: number; crossListed: number; requiresSPN: number };
    coreCodes: Record<string, number>;
  };
  courses: CatalogCourse[];
}
