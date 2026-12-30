# CLAUDE.md

Reminders for Albion away and cup ticket sales, in a dedicated iCloud
calendar ("Albion tickets"). How the club's pages are built:
`docs/superpowers/notes/2026-11-13-source-recon.md`.

## Hard rules

- **Never request `tickets.brightonandhovealbion.com`** (DataDome bot
  detection; it risks the user's season-ticket account). `fetch.fetch` refuses
  every host but the main website. The ticket site reaches the tool only as a
  PDF the user saved by hand (`albion import`).
- Never log in, touch purchase flows or disguise a request. One request at a
  time, 2 s apart, honest User-Agent with no email.
- **Only the "Albion tickets" calendar is ever changed.** EventKit's access
  reaches every calendar, so `calendar.js` refuses an event ID found elsewhere.
- Never silently miss: anything unreadable becomes a "check this" event.
- A failed fetch or calendar write never removes or loses an event: only
  successes are recorded, and failures retry next run.
- Notice times are anchored to first-seen times, so two-hourly runs are
  idempotent and never re-fire alerts.
- Status labels ("BUY", "Sold Out") mean nothing before the first sale stage
  opens. Sale dates decide.
- No personal data in tracked files (points live in `data/state.json`).
- Tests never touch the network or the real calendar (`FakeCalendar`, or
  `MacCalendar` with a stand-in command). Check behaviour with `--dry-run`.
- While developing, run the quick core, `uv run pytest -m "not slow"`. A test
  taking a second or more carries `@pytest.mark.slow`; run the full suite before
  a pull request (CI and `uvup-all.sh` always do).

## Conventions

uv, Python ≥ 3.15 (latest only), src layout, Click is the only runtime dependency, British
English, feature branches only.

## Layout

`fetch` → `discover` (Ticket and Fixture News in the all-news listing) →
`parse_article`/`parse_stages`/`dates` (article → `Match`) → `rules`
(`Outcome`) → `records` (match → record + notices) → `notices` → `sync` →
`calendar_app`; `fixtures_page` corrects the records in between. `run.py` wires the check, `importing.py` saved pages; `cli.py`
holds only commands, with `upcoming.py` and `history.py` rendering and
`display.py` the shared table and date helpers.
`cli.py` prints through `display.echo`, never `click.echo`: it gives every date's
weekday and time their set colours (`DAY_COLOURS`, `TIME_COLOURS`). `model.py` defines keys,
seasons and slugs once (`match_key`, `season_of`, `url_slug`).

- **Calendar:** `calendar.js` (EventKit via `osascript`) takes one batch per
  run and prints a JSON result line per change as it goes. Event IDs are
  `calendarItemExternalIdentifier`. JXA wraps ObjC values: compare numbers
  with `Number(…)`, and get `CLLocation` via `NSClassFromString`.
  Each event's URL is `albion-tickets:<notice key>`, and a create first looks
  for that key: a write whose reply was lost (run cut short) is updated, never
  duplicated. `albion tidy` lists or removes events the state doesn't track;
  older records may hold the local ID (`calendarItemIdentifier`), so both count.
- **Saved pages:** `ticket_page` reads the Away/Home Games PDF (PDFKit via
  `pdf_text.js`); `importing.run_import` adds matches with `source: import`. The
  club's news wins: import skips matches an article tracks, and
  `records.adopt_import` hands an imported match to its article by fixture day.
  `state.last_import` drives one event (`IMPORT_KEY`) asking for fresh pages
  three weeks on at 7pm, then weekly until done; each import moves it on.
  Each check rebuilds their sale events from the record
  (`records.refresh_sales`), so a change in how sale events look needs no
  fresh import.
- **Records:** `MatchRecord.summary` is rebuilt every check. What only a saved
  page gives lives beside it: `page_sold_out` (the year-on-year sell-out
  level, read via `sold_out_at()`) and `venue`. `state.have_tickets`
  (`albion got`) leaves a match only its fixture and kick-off-change events.
- **Grounds:** `venues.GROUNDS` holds each Premier League ground's postal
  address and map pin; other grounds come from saved pages (`state.venues`)
  and are pinned by Maps when written. Update `GROUNDS` each summer.
- **Fixture News:** `fixture_news` reads moves, postponements and cup draws
  from an article's sentences; `news_updates` matches each to a tracked match
  (same club and end; nearest date when unsure, else "check this") and records
  it in `MatchRecord.news`, which beats any older source (`with_news`). Read
  about daily for a week; draws create matches with `source: draw`.
  Cup draws are read whatever the category (`discover.draw_articles`): the
  2026-27 FA Cup third-round draw was filed as "Club news", told in prose
  ("away to Fulham") with a weekend date and no weekday.
- **Fixtures page:** `fixtures_page` reads `/fixtures-first-team-men` on every
  check, after the articles: it confirms cup dates, corrects kick-offs and adds
  cup ties no article gave (league games still come from the ticket pages). It
  beats every source except an article under a week old; when those disagree the
  article's time stays and a "check this" (`check:fixtures:…`, first seen in
  `state.page_checks`) asks. Its `IsTBA` is "false" even for matches months
  ahead, so it never proves a time is final. Saved ticket pages can show a
  European away game in local time (Panathinaikos, 10pm for 8pm); this corrects
  it. Tests have the page off (`conftest.py`) unless they turn it on.
- **Europe:** `config.EUROPEAN_ROUNDS` lists the season's knockout rounds;
  `europe.statuses` makes each reached (config, or a tracked tie in it),
  pending, or out (previous round over four days with no tie). Each untied leg
  of a round not out gets a placeholder (`europe:…`), "NOT YET QUALIFIED" when
  pending; a real tie replaces it and going out removes it (`europe.owners` are
  always settled). Fixtures-page rows for a leg with no opponent yet
  (`fixtures_page.undrawn`) tell home or away and kick-off (`state.europe_legs`,
  via `europe.learn`), so a placeholder learns "(at home)" and the Amex itself. A league game on the Friday or Saturday after a reached
  round's Thursday shows on the Sunday at 2pm, "moved to Sunday: unconfirmed"
  (`europe.shown`); after a pending one it only gets a note. Never recorded: the
  club's real date takes over as an ordinary move. Update the rounds each season.
- **Home or away** before the draw, best first: the fixtures page
  (`state.europe_legs`); the supporter-information page, which names the home
  leg's day (so the round's other leg is away); UEFA's seeding
  (`europe.seeded_home`, from `config.EUROPEAN_LEAGUE_POSITION`): the higher
  league-phase place hosts the second leg, and beating a higher-placed club takes
  its place. Set the position each season.
- **European home-leg sales:** `config.EUROPEAN_INFO_PATHS`
  (`/uefa-conference-supporter-info`, main website despite the ticket menu)
  is read each check while a European leg may come. `europe_page` reads the
  "Home fixture on sale dates" lines and the "match will take place on" day;
  `europe.read_page` keeps them in `state.europe_tickets` (first-seen anchored,
  sale-moved alerts), and `europe.sales` rebuilds the reminder from the state
  every run (`sale:<placeholder owner>`), so a failed read loses nothing.
  `history` and `export` list the leg too (`europe.with_home_legs`): "to be
  drawn" before the draw, then its sale on the real tie; never recorded.
  `albion got "round of 16"` silences it. Unreadable pages become
  `check:europe-info-…`.
- Each check also rebuilds the fixture event of every tracked match it didn't
  read (`records.refresh_fixtures`), so a change in how events look reaches all.
