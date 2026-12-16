"""Step 7: the result tables, as Markdown, recomputed from what is on disk.

Definitions:

* **Eligible**: ``scored``, ``disabled`` or ``paid`` -- a real post in the period
  that the detector could have scored. Every other outcome is excluded, not missing.
* **AI share** of a scored post: ``fraction_ai + fraction_ai_assisted``.
* **Label** of a scored post, with the thresholds of Pangram's document rule
  (Pangram 4 model card): **Human** when ``fraction_human >= 0.90``, **AI** when
  the AI share is ``>= 0.80``, **Mixed** otherwise. Pangram counts only
  AI-generated text towards the 80%; here AI-assisted text counts too.
* **Opt-out**: ``disabled``. Its share is of *free* posts: scored or disabled.
* Three samples: **bestsellers**, **most-subscribed** (a publication on both
  lists counts in both) and **random** posts. **Combined** merges the three and
  counts each post once. It describes the sample, not Substack: nearly all of
  its posts come from the lists.
* **Posting frequency**: the eligible posts (free, 100+ words, not audio or
  video) a publication published in the period, from the census. For random
  posts it needs ``census --random``.
* A random post counts only once ``date`` places it inside the period.
* Random posts stand for **the rest of Substack**: one from a publication in
  any walked ranking is set aside (``--include-ranked`` keeps it), so the random
  sample does not overlap the lists and compares them with everything else.

Every interval is a 95% interval **clustered by publication**: AI use is close
to constant within a publication, so a publication's posts are not independent
draws. It is the linearised (sandwich) variance of a ratio estimator over
publications, with the ``C / (C - 1)`` small-sample factor.

``--weight post`` (the default) counts each post once: with a ``--share``
sample that describes a list's writing as a whole. ``--weight publication``
gives each publication the same total weight: it describes the list's typical
publication, however often it posts.
"""

from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from math import sqrt
from typing import Any

from substack_pangram import store
from substack_pangram.census import posting_volume
from substack_pangram.config import DataDir, Period
from substack_pangram.rankings import LISTS, ranked_ids

ELIGIBLE = ("scored", "disabled", "paid")
EXCLUDED = ("dead", "unsupported_media", "pre_cutoff", "too_short", "error")
FRAMES = (*LISTS, "random")
COMBINED = "combined"  # the three samples merged, each post once
LISTED = "listed"  # the two lists merged, each post once
LABELS = {
    "bestsellers": "Bestsellers",
    "most_subscribed": "Most-subscribed",
    "random": "Random",
    COMBINED: "Combined",
    LISTED: "Both lists merged",
}
HUMAN_MIN = 0.90
AI_MIN = 0.80
VERDICTS = ("AI", "Mixed", "Human")
RANK_BANDS = ((0, 10), (10, 25), (25, 50), (50, 100))
LENGTH_BANDS: tuple[tuple[int, int | None], ...] = ((0, 300), (300, 1000), (1000, 3000), (3000, 6000), (6000, None))
# Eligible posts in the period. Over the study's 99 days, about: under 1 a week, 1-2, 2-7, and daily or more.
VOLUME_BANDS: tuple[tuple[int, int | None], ...] = ((1, 10), (10, 30), (30, 100), (100, None))
MIN_GROUP_POSTS = 100
MIN_BAND_POSTS = 30


@dataclass(frozen=True)
class Post:
    post_id: int
    frames: tuple[str, ...]
    outcome: str
    ai: float | None
    human: float | None
    cluster: int | str
    lists: dict[str, dict[str, Any]]  # list name -> {"category", "rank"}
    language: str | None
    wordcount: int | None
    inside: bool | None  # random posts: dated inside the period; listed posts: always True
    # Set aside from the random sample: its publication is ranked (unless --include-ranked).
    ranked_publication: bool = False
    volume: int | None = None  # eligible posts its publication published in the period; None if not read

    @property
    def label(self) -> str | None:
        """The label of a scored post: Human, AI or Mixed (see the module docstring). ``None`` if not scored."""
        if self.ai is None or self.human is None:
            return None
        if self.human >= HUMAN_MIN:
            return "Human"
        # The shares have two decimals; their float sum can fall just short of 0.80.
        return "AI" if round(self.ai, 2) >= AI_MIN else "Mixed"


def load_posts(data: DataDir, period: Period, include_ranked: bool = False) -> list[Post]:
    ranked = set() if include_ranked else ranked_ids(data)
    worklist = {e["post_id"]: e for e in store.read(data.worklist_file)}
    dates = store.latest_by_post(store.read(data.dates_file))
    volume = posting_volume(data)
    posts = []
    for post_id, row in store.latest_by_post(store.read(data.scans_file)).items():
        entry = worklist.get(post_id, {})
        dated = dates.get(post_id, {})
        ai = human = None
        shares = (row["fraction_ai"], row["fraction_ai_assisted"], row["fraction_human"])
        if row["outcome"] == "scored" and None not in shares:
            ai, human = shares[0] + shares[1], shares[2]
        publication = row.get("publication_id") or entry.get("publication_id") or dated.get("publication_id")
        language = row.get("publication_language") or entry.get("language")
        frames = tuple(row["frames"])
        posts.append(
            Post(
                post_id=post_id,
                frames=frames,
                outcome=row["outcome"],
                ai=ai,
                human=human,
                cluster=int(publication) if publication is not None else f"post-{post_id}",
                lists=entry.get("lists") or {},
                language=language.split("-")[0].lower() if isinstance(language, str) else None,
                wordcount=entry.get("wordcount") or dated.get("wordcount"),
                inside=True if set(frames) & set(LISTS) else period.contains(dated.get("post_date")),
                ranked_publication=publication is not None and int(publication) in ranked,
                volume=volume.get(int(publication)) if publication is not None else None,
            )
        )
    return posts


def counts_toward(post: Post, frame: str) -> bool:
    if frame in (COMBINED, LISTED):
        return any(counts_toward(post, f) for f in (FRAMES if frame == COMBINED else LISTS))
    if frame not in post.frames:
        return False
    return frame != "random" or (post.inside is True and not post.ranked_publication)


Weigher = Callable[[list[Post]], list[float]]


def per_post(posts: list[Post]) -> list[float]:
    return [1.0] * len(posts)


def per_publication(posts: list[Post]) -> list[float]:
    sizes = Counter(p.cluster for p in posts)
    return [1.0 / sizes[p.cluster] for p in posts]


def estimate(
    posts: list[Post], value: Callable[[Post], float], weigh: Weigher, z: float = 1.96
) -> tuple[float, float, float]:
    """Weighted share or mean of ``value`` and its publication-clustered 95% interval, as percentages."""
    if not posts:
        return (0.0, 0.0, 0.0)
    totals: dict[int | str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for post, w in zip(posts, weigh(posts), strict=True):
        totals[post.cluster][0] += w * value(post)
        totals[post.cluster][1] += w
    n = sum(size for _, size in totals.values())
    p = sum(k for k, _ in totals.values()) / n
    c = len(totals)
    if c < 2:
        return (100 * p, 100 * p, 100 * p)
    half = z * sqrt(c / (c - 1) * sum((k - p * size) ** 2 for k, size in totals.values()) / (n * n))
    return (100 * p, 100 * max(p - half, 0.0), 100 * min(p + half, 1.0))


def fmt(est: tuple[float, float, float]) -> str:
    return f"{est[0]:.1f}% ({est[1]:.1f}-{est[2]:.1f})"


def scored(posts: list[Post], frame: str) -> list[Post]:
    return [p for p in posts if counts_toward(p, frame) and p.ai is not None]


def is_(verdict: str) -> Callable[[Post], float]:
    return lambda p: float(p.label == verdict)


def free(posts: list[Post], frame: str) -> list[Post]:
    """Scored or opted-out posts: the base of every opt-out share."""
    return [p for p in posts if counts_toward(p, frame) and (p.ai is not None or p.outcome == "disabled")]


def _header(frames: tuple[str, ...] = FRAMES) -> list[str]:
    return ["| | " + " | ".join(LABELS[f] for f in frames) + " |", "|---|" + "---:|" * len(frames)]


def _sample_section(posts: list[Post]) -> str:
    rows = ["## The sample", "", *_header()]
    rows.append("| Scanned | " + " | ".join(f"{sum(f in p.frames for p in posts):,}" for f in FRAMES) + " |")
    for outcome in EXCLUDED:
        rows.append(
            f"| `{outcome}` | "
            + " | ".join(f"{sum(f in p.frames and p.outcome == outcome for p in posts):,}" for f in FRAMES)
            + " |"
        )
    live = [p for p in posts if "random" in p.frames and p.outcome != "dead"]
    where = Counter("inside" if p.inside else ("undated" if p.inside is None else "outside") for p in live)
    rows += [
        "",
        f"Random posts: of {len(live):,} that exist, {where['inside']:,} are inside the period, "
        f"{where['outside']:,} outside it and {where['undated']:,} undated. Only those inside count below.",
    ]
    set_aside = sum(1 for p in live if p.inside and p.ranked_publication)
    if set_aside:
        rows.append(
            f"{set_aside:,} of those inside are from ranked publications and are set aside, so the random sample "
            "stands for the rest of Substack (`--include-ranked` keeps them)."
        )
    return "\n".join(rows)


def _eligibility_section(posts: list[Post], weigh: Weigher) -> str:
    rows = ["## What could be measured (share of eligible posts)", "", *_header()]
    eligible = {f: [p for p in posts if counts_toward(p, f) and p.outcome in ELIGIBLE] for f in FRAMES}
    rows.append("| Eligible posts | " + " | ".join(f"{len(eligible[f]):,}" for f in FRAMES) + " |")
    for outcome, label in (("scored", "Scored"), ("disabled", "Detection disabled"), ("paid", "Paywalled")):
        cells = [fmt(estimate(eligible[f], lambda p, o=outcome: float(p.outcome == o), weigh)) for f in FRAMES]
        rows.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _label_section(posts: list[Post], weigh: Weigher) -> str:
    frames = (*FRAMES, COMBINED)
    rows = ["## Labels (share of scored posts)", "", *_header(frames)]
    groups = {f: scored(posts, f) for f in frames}
    rows.append("| Scored posts | " + " | ".join(f"{len(groups[f]):,}" for f in frames) + " |")
    rows.append("| Publications | " + " | ".join(f"{len({p.cluster for p in groups[f]}):,}" for f in frames) + " |")
    measures = [(f"**{v}**", is_(v)) for v in VERDICTS] + [("Mean AI share of the text", lambda p: p.ai or 0.0)]
    for label, value in measures:
        rows.append(f"| {label} | " + " | ".join(fmt(estimate(groups[f], value, weigh)) for f in frames) + " |")
    return "\n".join(rows)


def _opt_out_section(posts: list[Post], weigh: Weigher) -> str:
    frames = (*FRAMES, COMBINED)
    rows = ["## Labels with opt-outs (share of free posts: scored or opted out)", "", *_header(frames)]
    groups = {f: free(posts, f) for f in frames}
    rows.append("| Free posts | " + " | ".join(f"{len(groups[f]):,}" for f in frames) + " |")
    measures = [(v, is_(v)) for v in VERDICTS] + [("Opt-out", lambda p: float(p.outcome == "disabled"))]
    for label, value in measures:
        rows.append(f"| {label} | " + " | ".join(fmt(estimate(groups[f], value, weigh)) for f in frames) + " |")
    return "\n".join(rows)


def _grouped_section(title: str, groups: dict[str, list[Post]], weigh: Weigher, order: list[str] | None = None) -> str:
    rows = [title, "", "| | Scored posts | Publications | AI | Mixed | Human |", "|---|" + "---:|" * 5]
    keys = order or sorted(groups, key=lambda k: estimate(groups[k], is_("AI"), weigh)[0], reverse=True)
    for key in keys:
        members = groups.get(key, [])
        if not members or (order is None and len(members) < MIN_GROUP_POSTS):
            continue
        cells = [fmt(estimate(members, is_(v), weigh)) for v in VERDICTS]
        rows.append(f"| {key} | {len(members):,} | {len({p.cluster for p in members}):,} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _category_section(posts: list[Post], weigh: Weigher, name: str) -> str:
    groups: dict[str, list[Post]] = defaultdict(list)
    for post in scored(posts, name):
        placed = post.lists[name] if name != LISTED else next(post.lists[n] for n in LISTS if n in post.lists)
        groups[placed["category"]].append(post)
    return _grouped_section(f"## By category ({LABELS[name].lower()})", groups, weigh)


def _rank_section(posts: list[Post], weigh: Weigher) -> str:
    groups: dict[str, list[Post]] = defaultdict(list)
    order = []
    for name in LISTS:
        for lo, hi in RANK_BANDS:
            label = f"{LABELS[name]} {lo + 1}-{hi}"
            order.append(label)
            groups[label] = [p for p in scored(posts, name) if lo <= p.lists[name]["rank"] < hi]
    groups["Random"] = scored(posts, "random")
    return _grouped_section(
        "## By rank in the category's list (random for reference)", groups, weigh, [*order, "Random"]
    )


def _language_section(posts: list[Post], weigh: Weigher, name: str) -> str:
    groups: dict[str, list[Post]] = defaultdict(list)
    for post in scored(posts, name):
        groups[post.language or "unknown"].append(post)
    return _grouped_section(f"## By the publication's declared language ({LABELS[name].lower()})", groups, weigh)


def _banded_section(
    title: str,
    posts: list[Post],
    weigh: Weigher,
    measure: Callable[[Post], int | None],
    bands: tuple[tuple[int, int | None], ...],
) -> str:
    """Labels and opt-outs by a number (length, posting frequency), for each sample and the three combined."""
    rows = [title, "", "| | Free posts | Scored posts | AI | Mixed | Human | Opt-out |", "|---|" + "---:|" * 6]
    for name in (*FRAMES, COMBINED):
        known = [(p, n) for p in free(posts, name) if (n := measure(p)) is not None]
        for lo, hi in bands:
            members = [p for p, n in known if n >= lo and (hi is None or n < hi)]
            verdicts = [p for p in members if p.ai is not None]
            if len(verdicts) < MIN_BAND_POSTS:
                continue
            label = f"{lo:,}-{hi - 1:,}" if hi is not None else f"{lo:,}+"
            cells = [fmt(estimate(verdicts, is_(v), weigh)) for v in VERDICTS]
            cells.append(fmt(estimate(members, lambda p: float(p.outcome == "disabled"), weigh)))
            rows.append(
                f"| {LABELS[name]} {label} | {len(members):,} | {len(verdicts):,} | " + " | ".join(cells) + " |"
            )
    rows += ["", f"Rows with fewer than {MIN_BAND_POSTS} scored posts are left out."]
    return "\n".join(rows)


def render(data: DataDir, weight: str = "post", include_ranked: bool = False) -> str:
    period = data.read_period()
    posts = load_posts(data, period, include_ranked)
    weigh: Weigher = per_publication if weight == "publication" else per_post
    header = [
        "# Substack posts and Pangram's AI detection",
        "",
        f"Posts published {period.start} .. {period.end}. Weighting: per {weight}. "
        "Intervals are 95%, clustered by publication.",
    ]
    sections = [
        "\n".join(header),
        _sample_section(posts),
        _eligibility_section(posts, weigh),
        _label_section(posts, weigh),
        _opt_out_section(posts, weigh),
        *(_category_section(posts, weigh, n) for n in (*LISTS, LISTED)),
        _rank_section(posts, weigh),
        *(_language_section(posts, weigh, n) for n in LISTS),
        _banded_section("## By length in words", posts, weigh, lambda p: p.wordcount, LENGTH_BANDS),
        _banded_section(
            "## By posting frequency (eligible posts the publication published in the period)",
            posts,
            weigh,
            lambda p: p.volume,
            VOLUME_BANDS,
        ),
    ]
    return "\n\n".join(sections) + "\n"


def summary(data: DataDir) -> dict[str, Any]:
    """A few headline numbers, for scripts."""
    posts = load_posts(data, data.read_period())
    return {f: {"scored": len(scored(posts, f))} for f in FRAMES}
