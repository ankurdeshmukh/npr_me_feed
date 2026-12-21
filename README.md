# My Morning Edition: a daily Overcast feed

Every morning, a GitHub job reads NPR's Morning Edition podcast feed and
publishes a podcast feed. Each story is one episode, played straight from
NPR's own audio. Stories are numbered (01, 02…) in the order they aired.

## Overcast tips

- Open the podcast's settings, set **Episode order: Oldest first**, and turn
  on **auto-download**. Story 01 then plays first and each story runs into
  the next.
- For one tap every morning, add the podcast to a playlist and press play
  on that playlist.

## Setup

The source feed URL contains an API key, so it is not stored in the code. Add
it as a repository secret named `SOURCE_FEED_URL` (Settings → Secrets and
variables → Actions).

## How it runs

- It runs six times between about 4:45 and 6:45 AM Eastern, so the feed is
  ready before 7. Each run only adds stories that weren't in the feed yet.
- The feed holds only the latest day NPR has posted: today's on a weekday once
  it's up, otherwise the last weekday's. Earlier days drop off.
- To rename the show, change `FEED_TITLE` in the same file.

## If a run fails

`No Morning Edition stories found` or an HTTP error in the run log means the
source feed changed or the API key stopped working. Check that the URL in
`SOURCE_FEED_URL` still opens.
