# substack-pangram-methodology

How much of what is published on Substack is written by AI, measured with
**Substack's own AI detector**: the Pangram integration behind the reader's
*Scan for AI text* menu. And how the publications readers know best,
Substack's bestsellers and its most-subscribed publications, compare with the
rest of Substack.

This repository has the code to reproduce the study. It has no data: every
step collects its data from Substack's public endpoints into `./data/`, which
git ignores.

## What it measures

For every post it scans, the detector answers with the share of the text that
is human, AI-assisted and AI-generated, or says why it can't score the post:
the author turned detection off, the post is paywalled, too short, audio or
video, or published before detection started (21 July 2026, 15:30 UTC).

The study draws three samples of posts published in one period:

| Sample | What it is | How its posts are drawn |
|---|---|---|
| **Top bestsellers** | Each category's top 100 on Substack's bestseller pages (`substack.com/leaderboard/<category>`), which Substack ranks by paid subscriptions | Every post each publication published in the period is listed (the *census*), and a share of its eligible posts is drawn at random. |
| **Most-subscribed** | Each category's top 100 by the subscriber count Substack displays ("Over N subscribers"), over every publication in the category's free and paid rankings, 500 deep. Publications that hide their count are left out. | The same as for bestsellers. A publication on both lists is in both samples. |
| **Random posts** | The rest of Substack, including publications nobody reads | Post IDs drawn uniformly from the ID range covering the period. Each is then dated and kept only if it was published in the period, and not by a publication in the rankings. |

## Requirements

- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- No API keys. Every endpoint is public and unauthenticated.

```bash
uv sync
uv run pytest        # offline, a few seconds
```

## Reproducing the study

Run the six steps in order. Each one can be interrupted and re-run: it skips
what is already on disk.

```bash
# 1. Both rankings of every category, 500 deep, and the two lists built from them (~30 min)
uv run substack-pangram rankings

# 2. Every post the listed publications published in the period (~3 s per publication)
uv run substack-pangram census --end 2026-10-28T00:00:00+00:00
uv run substack-pangram census              # re-run to retry archives that failed
uv run substack-pangram census-summary      # how complete it is

# 3. Draw the lists' posts and the random post IDs into the worklist
uv run substack-pangram sample --share 0.8 --random-ids 12000

# 4. Scan every post against the detector (14,000-24,000 posts a day)
uv run substack-pangram scan
uv run substack-pangram scan --retry-errors # ask again about requests that never got an answer

# 5. Date the random posts (one request per post that exists)
uv run substack-pangram date

# 6. The result tables, as Markdown
uv run substack-pangram report                       # each post counts once
uv run substack-pangram report --weight publication  # each publication counts once
uv run substack-pangram report --include-ranked      # random posts = all of Substack
```

Run `rankings` close to the day you want the lists to describe: the rankings
change every day, and the lists are a snapshot of the day they were walked.
`uv run substack-pangram lists` rebuilds the lists from `data/rankings.jsonl`
without new requests, for example with `--size 50`.

`--start` (default: the detection start) and `--end` set the period on the
first `census` run. Every later step reads it from `data/period.json`.

Try it small first: `rankings --depth 25 --size 5`, `census --limit 20`,
`sample --random-ids 50`, `scan --limit 30`.

### Our numbers

The published figures use the defaults above: lists walked on 13 November
2026, posts published from 21 July 2026, 15:30 UTC, to the end of 27 October
2026 (`--end 2026-10-28T00:00:00+00:00`), `--share 0.8` and 12,000 random IDs.
With those, `report` gave:

| Mean AI share of the text | Bestsellers | Most-subscribed |
|---|---:|---:|
| `--weight post` | 15.4% (12.1-18.7) | 22.1% (19.0-25.3) |
| `--weight publication` | 13.8% (12.8-14.8) | 20.1% (19.0-21.3) |

A new run will not give exactly these. The rankings, and so the lists, are
those of the day you walk them. Posts paywalled or deleted since are no longer
eligible. And the random draw and the detector's answers are new. Expect the
same picture, not the same digits.

### Sampling choices

- **`--share 0.8`** (default) draws 80% of each listed publication's eligible
  posts, rounded up per publication. Every post has about the same chance of
  being drawn, so `report` describes a list's writing as a whole.
- **`--per-publication 3`** draws at most 3 posts per publication instead. It is
  much cheaper and gives each publication about the same weight.
- Either way, `report --weight publication` answers "what does a list's typical
  publication look like", and `report --weight post` (the default) answers
  "what share of the list's posts".
- *Eligible* means free, at least 100 words, and not a podcast or video: a post
  the detector can score.
- The random posts' ID range is estimated from the census (see
  `src/substack_pangram/sample.py`). Pass `--band LO HI` to set it yourself.

## Output files (`data/`)

| File | One row per | Key fields |
|---|---|---|
| `rankings.jsonl` | ranking appearance | `category`, `variant` (`paid` or `all`), `rank` (0 = top), `publication_id`, `domain`, `subscriber_label` (`"738K+"`, or `null` if hidden) |
| `lists.jsonl` | list entry | `list` (`bestsellers` or `most_subscribed`), `category`, `rank`, `publication_id`, `subscribers` |
| `publications.jsonl` | listed publication | `publication_id`, `domain`, `language`, `lists` (each list it is on, with its `category` and `rank`) |
| `census.jsonl` | listed publication | `posts` in the period (`id`, `post_date`, `audience`, `wordcount`, `type`), `reached_start` |
| `sample.json` | — | the draw's seed, share and random ID range |
| `worklist.jsonl` | post to scan | `post_id`, `frames` (`bestsellers`, `most_subscribed`, `random`, or several), publication fields |
| `scans.jsonl` | scan attempt | `outcome`, `fraction_ai`, `fraction_ai_assisted`, `fraction_human`, `http_status` |
| `dates.jsonl` | random post lookup | `post_date`, `audience`, `wordcount`, `publication_id` |

The report's definitions:
- **Eligible** = `scored`, `disabled` or `paid`.
- **AI share** = `fraction_ai + fraction_ai_assisted`.
- The random sample leaves out posts from any publication in the walked
  rankings, so it stands for the rest of Substack and doesn't overlap the
  lists. `--include-ranked` keeps them, making it a sample of all of Substack.
- Every interval is a 95% interval clustered by publication.
- **Two ways to count.** `--weight post` describes a list's writing as a whole;
  `--weight publication` describes its typical publication. Prolific
  publications use more AI, so the two differ, and both are worth reporting.

## Endpoints

| Step | Endpoint | Pace |
|---|---|---|
| rankings | `substack.com/api/v1/categories`, `/api/v1/category/public/<id>/{paid,all}?page=N` | 1 request/s |
| census | `<publication>/api/v1/archive?sort=new&limit=25&cursor=…` | 2 requests/s |
| scan | `substack.com/api/v1/pangram/detection/p-<post_id>` | 1 request / 2.5 s |
| date | `substack.com/api/v1/posts/by-id/<post_id>` | 1 request / 2.5 s |

None of these is documented, and the limits above were measured, not
published. The detection endpoint answers 429 above about one request every
2.5 seconds, and the scanner backs off when it does. Please keep the pace:
running several scanners in parallel gets around the limit instead of
honouring it.

The archive endpoint changed in November 2026, from offset paging to cursor
paging with at most 25 posts per page. If Substack changes an endpoint again,
the step that uses it stops or records errors. It does not write partial
results that look complete.

## Things to know

- **`/paid` is the bestseller page.** It returns the publications at
  `substack.com/leaderboard/<category>`, in the same order. `/all` returns the
  same list as `/free`, which no web page shows. Substack does not publish how
  it orders either.
- **Subscriber counts are rounded and partly hidden.** The displayed count is a
  lower bound ("Over 738,000"), free and paid subscribers together, and some
  publications hide it. Counts tie often, hence the tie-break in
  `src/substack_pangram/rankings.py`.
- **Paywalls weigh most on bestsellers.** The detector can't score paid posts,
  and bestsellers put a larger share of their posts behind the paywall, so for
  them above all the study measures what they give away, not what they sell.
- **The census reflects today.** Posts paywalled or deleted since they were
  published are not eligible. In our run, about 8% of posts scored as free
  had been paywalled weeks later.
- **The detector is a black box.** Its accuracy, and its error rate outside
  English, are not measured here, and its model version is not exposed. To
  check that its verdicts haven't drifted over a long run, rescan a random
  sample of scored posts and compare.
- **Opt-outs are not random.** About one listed post in seven has detection
  turned off, more often on long posts. Nothing in the data shows what those
  posts contain.
