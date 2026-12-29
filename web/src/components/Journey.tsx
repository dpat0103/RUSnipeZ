import type { ReactNode } from "react";
import type { Meta } from "../api/types";
import { duration } from "../lib/format";

type Config = Pick<Meta, "pollSeconds" | "rules">;

const ICONS = {
  pick: <path d="M12 5v14M5 12h14" />,
  watch: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
      <circle cx="12" cy="12" r="2.6" />
    </>
  ),
  spot: (
    <>
      <circle cx="12" cy="12" r="7" />
      <path d="M12 2v5M12 17v5M2 12h5M17 12h5" />
    </>
  ),
  check: (
    <>
      <path d="M12 3 4.5 6v5.5c0 4.6 3.2 8 7.5 9.5 4.3-1.5 7.5-4.9 7.5-9.5V6L12 3Z" />
      <path d="m8.8 12 2.3 2.3 4.2-4.4" />
    </>
  ),
  alert: (
    <>
      <path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15L6 16.5Z" />
      <path d="M10 21h4" />
    </>
  ),
  register: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m8 12.2 2.8 2.8 5.2-5.6" />
    </>
  ),
};

function Step({
  icon,
  who,
  tone,
  title,
  text,
  visual,
  considers,
}: {
  icon: keyof typeof ICONS;
  who: string;
  tone: "you" | "bot" | "guard" | "open";
  title: string;
  text: string;
  visual: ReactNode;
  considers: string[];
}) {
  return (
    <li className="journey-step" data-tone={tone}>
      <span className="journey-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24">{ICONS[icon]}</svg>
      </span>
      <div className="journey-card">
        <div className="journey-story">
          <span className="journey-who">{who}</span>
          <h3>{title}</h3>
          <p>{text}</p>
          <div className="journey-visual">{visual}</div>
        </div>
        <div className="journey-considers">
          <span>What it takes into account</span>
          <ul>
            {considers.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      </div>
    </li>
  );
}

function Chip({ tone, children }: { tone?: "open" | "closed" | "guard" | "button"; children: ReactNode }) {
  return (
    <span className="journey-chip" data-tone={tone}>
      {children}
    </span>
  );
}

/** From a full section to a registration. The README shows a capture of this. */
export function Journey({ config: { pollSeconds, rules } }: { config: Config }) {
  const wait = duration(rules.changeGuardSeconds);
  return (
    <figure className="journey" aria-label="From a full section to your seat">
      <ol>
        <Step
          icon="pick"
          who="You"
          tone="you"
          title="Pick the section you want"
          text="Type /snipe in Discord with the index number, or start typing the course name."
          visual={
            <>
              <Chip tone="button">/snipe</Chip>
              <Chip>your section</Chip>
              <Chip tone="closed">Full</Chip>
            </>
          }
          considers={[
            `Up to ${rules.watchLimit} sections per term`,
            `Discord accounts must be ${rules.minAccountAgeDays}+ days old`,
            "Your first snipe sends a hello, so closed DMs show up early",
            "Ask about a section that is already open and it tells you",
          ]}
        />
        <Step
          icon="watch"
          who="RU SnipeZ"
          tone="bot"
          title="It watches Rutgers for you"
          text={`Every ${pollSeconds} seconds, day and night, it asks Rutgers which sections are open.`}
          visual={
            <>
              <Chip>New Brunswick</Chip>
              <Chip>Newark</Chip>
              <Chip>Camden</Chip>
              <Chip>Off-campus</Chip>
            </>
          }
          considers={[
            "One request covers every student, so Rutgers isn't hammered",
            `Course names and instructors refresh every ${rules.catalogRefreshHours} hours`,
            "If Rutgers errors out, it backs off and tries again",
            "If part of the service crashes, it restarts itself",
          ]}
        />
        <Step
          icon="spot"
          who="RU SnipeZ"
          tone="bot"
          title="It catches the moment a seat opens"
          text="Full on the last check and open on this one means a seat just freed up."
          visual={
            <>
              <Chip tone="closed">Last check: full</Chip>
              <span className="journey-to">→</span>
              <Chip tone="open">This check: open</Chip>
            </>
          }
          considers={[
            "A seat that stays open doesn't message you again",
            "The first check only records what is already open",
            "Every opening is timed, and marked approximate after a gap",
          ]}
        />
        <Step
          icon="check"
          who="Safety check"
          tone="guard"
          title="It makes sure the seat is real"
          text="Rutgers sometimes sends an old list. A sudden flood of changes has to prove itself first."
          visual={
            <div className="journey-branch">
              <div>
                <Chip>A few changes</Chip>
                <span className="journey-to">→</span>
                <Chip tone="open">Goes straight through</Chip>
              </div>
              <div>
                <Chip>A sudden flood</Chip>
                <span className="journey-to">→</span>
                <Chip tone="guard">Held for {wait}</Chip>
              </div>
            </div>
          }
          considers={[
            "Still there after the wait: it counts",
            "Snaps back: thrown out, and remembered for next time",
            "What counts as a flood scales with the size of the term",
            "A restart doesn't make it forget what it was holding",
          ]}
        />
        <Step
          icon="alert"
          who="Alert"
          tone="open"
          title="Your phone buzzes"
          text="Everyone watching that section gets a Discord DM with the course, section and instructor."
          visual={
            <>
              <Chip tone="button">Register</Chip>
              <Chip>Snooze 1h</Chip>
              <Chip>Stop watching</Chip>
              <Chip>I got in</Chip>
            </>
          }
          considers={[
            "Longest-waiting students are sent first",
            "DMs closed: it posts in a private thread, without a phone ping",
            "Discord hiccup: it retries",
            "Seat gone before sending: no message",
            "Snoozed, or you left the server: it stays quiet",
            "Flags sections that need a special permission number",
            "With enough history, says how long seats there last",
          ]}
        />
        <Step
          icon="register"
          who="You"
          tone="you"
          title="You grab the seat"
          text="Register opens WebReg with the index filled in. You sign in and add it yourself."
          visual={
            <>
              <Chip tone="open">Got it</Chip>
              <span className="journey-or">or</span>
              <Chip tone="closed">Closed again</Chip>
            </>
          }
          considers={[
            "Never asks for your NetID or password",
            "Never registers for you",
            "If the seat closes, the message updates to say so",
            "Still watching? You'll hear about the next one",
          ]}
        />
      </ol>
      <figcaption>
        Every opening is also saved, which powers the history in Search and the trends in Insights.
      </figcaption>
    </figure>
  );
}
