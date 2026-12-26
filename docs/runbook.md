# Operations runbook

How to run RU SnipeZ. The website deploys from `main` through Vercel. The service and bot run
on one small Google Cloud VM and change only when you release them.

In the commands, `<server>` is the VM's address. On the server the code is in `/opt/rusnipez`,
secrets are in `/opt/rusnipez/.env`. Before running any `$compose` command:

```bash
cd /opt/rusnipez
compose="docker compose -f compose.yaml -f compose.prod.yaml"
```

Never run a second copy of the bot with the production token while the server's is running.

## Check on the service

```bash
ssh -i ~/.ssh/rusnipez_oracle deploy@<server> /opt/rusnipez/deploy/status.sh
```

## Deploy a release

```bash
ssh -i ~/.ssh/rusnipez_oracle deploy@<server> /opt/rusnipez/deploy/release.sh
```

The script pulls `main`, builds, runs migrations, starts the new version and waits for a
healthy API with a fresh check of Rutgers. The same command serves releases with and without a
migration. It exits non-zero at the step that failed:

- **A failed pull, build or migration** leaves the old version running. Fix `main` and run it
  again.
- **A failed final check** means the new version is running but has not proved itself. Read the
  logs it prints. If Rutgers is down, check again later.

If a website change needs a new API route or field, release the service before merging the
website change.

## Add or retire a term

Terms are `<season><year>`: season `0` is Winter, `1` Spring, `7` Summer, `9` Fall, so `72027`
is Summer 2027.

1. Edit `RUSNIPEZ_ACTIVE_TERMS` in `/opt/rusnipez/.env`. The first term is the website's
   default.
2. Run `$compose up -d`.
3. Check `status.sh` and the term picker on the website.

Add a term once Rutgers publishes its catalog. **Removing a term deletes its watches as soon
as the service restarts**, and only a backup can bring them back. Run `deploy/backup.sh` first,
and retire a term only after its add/drop period has ended.

## Recover after the kill switch or an IP change

The budget guard stops the VM when the month's cost reaches the limit. A stopped VM keeps its
disk and loses its public IP.

1. Find the cause of the cost in the Google Cloud billing report before restarting. The most
   likely one is outbound traffic.
2. While the month's cost is still at or above the limit, the guard stops the VM again at its
   next budget notification, several times a day. Either wait for the next billing month, or
   first raise `STOP_AT` on the `budget-guard` function, accepting the extra cost, and set it
   back afterwards.
3. Start the `rusnipez` VM in the Google Cloud console and note the new IP.
4. On the server, set `RUSNIPEZ_HOST` in `.env` to the new host name (`a-b-c-d.sslip.io` for
   IP `a.b.c.d`), then run `$compose up -d --force-recreate caddy`.
5. Change the `/api/*` rewrite in `vercel.json` to the same host and merge it through a pull
   request.
6. Check <https://rusnipez.com/api/health>.

## Rotate the Discord token

1. In the Discord developer portal, open the application, then **Bot**, then **Reset Token**.
2. Put the new value in `RUSNIPEZ_DISCORD_TOKEN` in `/opt/rusnipez/.env`. Don't paste it
   anywhere else.
3. Run `$compose up -d service`.
4. Confirm the bot shows as online and `/check` answers.

## Restore a backup

Backups run nightly to `/var/backups/rusnipez` (14 days) and to Cloud Storage; see
[the backup notes](../deploy/gcp/backups/README.md) for what is kept and where.

A restore replaces the database, so everything recorded since the dump is lost. Stop the
service and save the current database first:

```bash
$compose stop service
$compose exec -T db pg_dump -U rusnipez --format=custom rusnipez > /var/backups/rusnipez/pre-restore.dump
```

Then restore. `--single-transaction` changes nothing if any step fails:

```bash
$compose exec -T db pg_restore -U rusnipez -d rusnipez --clean --if-exists --single-transaction < /var/backups/rusnipez/<dump>
```

If it failed, stop here and read the error. If it succeeded, drop the alerts that were waiting
when the dump was taken, so nobody is told about a seat that has since gone, then start:

```bash
$compose exec -T db psql -U rusnipez -d rusnipez -c "UPDATE alerts SET status = 'failed', error = 'restored from backup' WHERE status = 'pending'"
$compose up -d
```

## Repair false mass events

If Rutgers' stale lists were recorded as real closings and reopenings, fix the cause first and
release it. Then take a backup (`deploy/backup.sh`) and use a script in `deploy/repair/`:

- `merge-small-blips.sql`: many small close-and-reopen pairs in one term. Its header gives the
  command. Run it with `apply=0` (a dry run) first, and within 14 days, while the poll log
  still covers them.

## Health emails

GitHub emails the owner when a run of `.github/workflows/health.yml` fails.

| Failure | Meaning | What to do |
|---|---|---|
| The request itself fails | Website, VM or database unreachable | Open `/api/health`; check the VM is running and `$compose ps` |
| "Live data is stale" | No successful check of Rutgers for 10 minutes | `$compose logs --tail 100 service`. If Rutgers is down, wait |
| "Alerts are stuck" | An alert has waited over 5 minutes | Check the bot is online; `$compose restart service` |

GitHub turns scheduled workflows off after 60 days without repository activity (#163). If no
runs appear under Actions, turn the workflow on again.

## `#admin-log` warnings

| Message | Meaning | What to do |
|---|---|---|
| `poll <term> failed` | Rutgers did not answer a check | Nothing unless it keeps repeating; polling backs off and retries |
| `poll <term> held` | The outage guard is waiting on a large change | Nothing. A stale list clears by itself; a real change applies after 10 minutes |
| `still holding a mass change` | A restart happened during a hold | Nothing |
| `rejected ... catalog` | A new catalog was far smaller than the stored one, so it was not used | Check Rutgers' Schedule of Classes; the next refresh retries |
| `catalog ... failed` | A catalog download failed | Nothing; it is retried within minutes |
| `alert <id> ... failed on attempt` | An alert could not be delivered | One person with closed DMs is normal; many at once means a Discord problem |
| `no #... channel for alert threads` | The fallback channel is missing | Run `rusnipez discord-setup` |
| `<name> crashed` / `stopped unexpectedly` / `restarting` | A part of the service failed and is being restarted | Read the logs; if it repeats, file a bug |
| `/<command> failed` | A slash command raised an error | Read the logs and file a bug |
