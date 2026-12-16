# How much of Substack is written by AI: methodology

**Question.** What share of the writing published on Substack is AI-generated,
by Substack's own measure? And how do the publications readers know best,
Substack's bestsellers and its most-subscribed publications, compare with the
rest of it?

**Period.** Posts published from 21 July 2026, 15:30 UTC (when Substack began
scanning new posts) up to the end of 27 October 2026 (UTC): 99 days.

## Instrument

Substack's own AI detector, supplied by Pangram. It is the check behind the
reader's *⋯ → Scan for AI text* menu, read from the public endpoint
`substack.com/api/v1/pangram/detection/p-<post_id>`. For a post it can score,
it returns the share of the text that is human, AI-assisted and AI-generated.
Otherwise it says why it can't score the post: the author turned detection off,
the post is paywalled, under 100 words, audio or video, or published before
detection started. We inherit Pangram's accuracy and don't measure it.

## Three samples

**Top bestsellers.** Each category's top 100 on Substack's bestseller pages
(`substack.com/leaderboard/<category>`), in all 34 categories with a
leaderboard, as listed on 13 November 2026, ranked by Substack by
[annual recurring revenue (ARR)](https://on.substack.com/p/a-new-view-for-leaderboards).
We read them from the public `/paid` ranking endpoint, which
matched the web pages row for row in the two categories we checked. 3,246
publications.

**Most-subscribed.** Each category's top 100 by the subscriber count Substack
displays: "Over N subscribers", free and paid together, a rounded lower bound.
They are ranked from every publication in the category's free and paid
rankings on 13 November, up to 500 deep in each. Publications that hide their
count are left out. 3,348 publications. 1,432 are on both lists.

Three newer categories are too small to fill a list: Beauty (40 bestsellers, 49
most-subscribed), Games (47 and 99) and Photography (59 bestsellers).

For both lists we listed each publication's posts in the period from its
archive, kept those that are free, at least 100 words, and not audio or video,
and drew at least 80% of them at random. The 871 publications not already in
our earlier sample (Substack's free category ranking, 500 deep, 27 August 2026)
were added on 26 November with the same rule.

| Posts | Listed | Scanned | Scored | Publications | Median/pub. |
|---|---:|---:|---:|---:|---:|
| Bestsellers | 44,364 | 85% | 34,076 | 2,661 | 7 |
| Most-subscribed | 47,057 | 86% | 35,532 | 2,849 | 7 |

**Random posts: the rest of Substack.** Post IDs are sequential numbers
assigned when a draft is created. We drew 12,000 IDs uniformly at random from
the ID ranges covering the period. 5,876 IDs were real public posts. We dated
each one and kept the 2,702 published inside the period. Setting aside the 174
from listed or earlier-ranked publications leaves the rest of Substack: 2,528
posts, 1,895 of them scored.

**Combined figures.** Where the three samples are merged, each post counts once:
55,089 scored posts, or 64,050 with the 8,961 whose authors opted out. A merged
figure describes this sample, not Substack as a whole: 97% of its posts come
from the two lists. The random posts are the estimate for the rest of Substack.

**Two ways to count.** Every post in a list has about the same chance of being
sampled, so an average over posts describes *the list's writing as a whole*;
weighting publications equally describes *its typical publication*. Prolific
publications use more AI, so the two differ. Counted by post, 10.3% (±3.2) of
bestsellers' scored posts are labelled AI, and 15.5% (±3.1) of the
most-subscribed's. Counted by publication, it is 8.7% (±0.9) and 13.8% (±1.0).
We report both.

## What counts

- **Scored posts**: AI, Mixed and Human shares are shares of these, unless
  opt-outs are shown next to them.
- **Free posts**: scored, or with detection turned off. Opt-out shares are shares
  of these. Paywalled, deleted, too short, or audio/video posts are excluded,
  not counted as missing.
- **What is measured**: one label per scored post, by Pangram's rule for a
  document (Pangram 4 model card): **Human** if at least 90% of the text is
  human, **AI** if at least 80% is AI-generated or AI-assisted (Pangram counts
  only AI-generated), **Mixed** otherwise. Counting AI-assisted text adds little:
  without it, 9.9% of bestsellers' scored posts would be AI instead of 10.3%.
- **Post length**: the word count Substack reports.
- **Posting frequency**: how many free text posts of at least 100 words the
  publication published in the 99 days: 1–9 (under 1 a week), 10–29 (about 1–2),
  30–99 (about 2–7) or 100 and more (daily or more). Paywalled posts are not
  counted, so a publication that mostly sells its posts looks less active than
  it is. For random posts we read the archives of the publications behind them
  on 11 December 2026; 41 of 2,080 could not be read and are left out.
- **Category and language** come from the publication (the category whose list
  it is on, and the language it declares).

## How sure the numbers are

A publication's posts are not independent: a writer who uses AI tends to use
it in every post. So every interval is a 95% interval *clustered by
publication*: ±3.2 points, not ±0.3, for the share of bestsellers' posts
labelled AI. Random posts almost never share a publication, so there the two agree.

## Checks

- **The detector held steady.** We rescanned 1,000 posts weeks after their
  first scan. 916 of the 918 scored both times kept their label.
- **The lists of posts are near complete.** An archive counted only if every
  page was read; failures were retried. 5,153 of the 5,162 listed publications
  (99.8%) were read. Of the other 9, 6 are invite-only.
- **No post is counted twice.** Each post counts once per list, and the random
  sample excludes listed and earlier-ranked publications.

## Limitations

- **Paywalls.** 54% of bestsellers' newsletter posts in the period are for
  paying subscribers only, against 39% for the most-subscribed. The detector
  can't score those, so for bestsellers above all we measure what they give
  away, not what they sell. About 8% of posts that were free when
  scanned were behind a paywall weeks later.
- **Opt-outs.** Authors turn detection off on about one free post in seven (14%);
  bestsellers far more on long posts (5% under 300 words, 29% over 6,000). If
  authors who use AI opt out more often, every AI figure here is an
  underestimate. Nothing in the data can show what those posts contain.
- **Detector accuracy.** It is not measured here, and AI detectors are widely
  reported to be less reliable outside English. Gaps between languages may
  describe the detector rather than the writing.
- **The lists.** Both are snapshots from 13 November 2026. Substack
  ranks bestsellers by ARR, but does not publish each publication's figure.
  Subscriber counts are rounded and partly
  hidden, and they measure audience size, not readership.
- **A few publications weigh a lot.** One publication on both lists wrote 573 of
  the posts labelled AI in Sports, so that category's interval is very wide.
  Read category figures with their intervals.
- **The random sample is small.** 1,895 scored posts: about ±2 points, too few
  to break down by category.

## Reproducing it

The [README](README.md) has the code and how to run it, without the data.
Resumable steps (rankings, census, sample, scan, date, report) collect
everything from Substack's public endpoints. The result tables are in
[RESULTS.md](RESULTS.md).
