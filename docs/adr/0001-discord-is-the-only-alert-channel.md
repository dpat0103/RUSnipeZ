# 0001. Discord is the only alert channel

- Status: Accepted
- Date: 2026-12-25
- Issue: #174

## Context

The plan after v3 added other ways to get alerts: sign-in with a Rutgers email, watches on the
website, email, web push and linking those accounts to Discord. That was about twenty large
issues. Discord use was still small: 19 alerts sent in total as of 15 December 2026.

## Decision

RU SnipeZ is not going multi-platform. Alerts go through Discord, and the website stays a
read-only view with no accounts.

## Options considered

- **Email first:** reaches students without Discord, but needs sign-in, sending services and a
  privacy page before the first alert.
- **Web push first:** needs sign-in too, and installing the site on a phone.
- **Neither yet:** grow the Discord server and revisit after Fall 2027 registration. Dropped in
  favor of a plain no.

## Consequences

- Work goes into the Discord alerts and the website's read-only view.
- We store no email addresses or push subscriptions.
- Students without Discord can browse the site but get no alerts.
- Changing this needs a new ADR.
