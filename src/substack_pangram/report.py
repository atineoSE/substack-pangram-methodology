"""Step 6: the result tables, as Markdown, recomputed from what is on disk.

Definitions:

* **Eligible**: ``scored``, ``disabled`` or ``paid`` -- a real post in the period
  that the detector could have scored. Every other outcome is excluded, not missing.
* **AI share** of a scored post: ``fraction_ai + fraction_ai_assisted``.
* Three samples: **bestsellers**, **most-subscribed** (a publication on both
  lists counts in both) and **random** posts.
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
from substack_pangram.config import DataDir, Period
from substack_pangram.rankings import LISTS, ranked_ids

ELIGIBLE = ("scored", "disabled", "paid")
EXCLUDED = ("dead", "unsupported_media", "pre_cutoff", "too_short", "error")
FRAMES = (*LISTS, "random")
LABELS = {"bestsellers": "Bestsellers", "most_subscribed": "Most-subscribed", "random": "Random"}
RANK_BANDS = ((0, 10), (10, 25), (25, 50), (50, 100))
LENGTH_BANDS: tuple[tuple[int, int | None], ...] = ((0, 300), (300, 1000), (1000, 3000), (3000, 6000), (6000, None))
MIN_GROUP_POSTS = 100


@dataclass(frozen=True)
class Post:
    post_id: int
    frames: tuple[str, ...]
    outcome: str
    ai: float | None
    cluster: int | str
    lists: dict[str, dict[str, Any]]  # list name -> {"category", "rank"}
    language: str | None
    wordcount: int | None
    inside: bool | None  # random posts: dated inside the period; listed posts: always True
    # Set aside from the random sample: its publication is ranked (unless --include-ranked).
    ranked_publication: bool = False


def load_posts(data: DataDir, period: Period, include_ranked: bool = False) -> list[Post]:
    ranked = set() if include_ranked else ranked_ids(data)
    worklist = {e["post_id"]: e for e in store.read(data.worklist_file)}
    dates = store.latest_by_post(store.read(data.dates_file))
    posts = []
    for post_id, row in store.latest_by_post(store.read(data.scans_file)).items():
        entry = worklist.get(post_id, {})
        dated = dates.get(post_id, {})
        ai = None
        if row["outcome"] == "scored" and row["fraction_ai"] is not None and row["fraction_ai_assisted"] is not None:
            ai = row["fraction_ai"] + row["fraction_ai_assisted"]
        publication = row.get("publication_id") or entry.get("publication_id") or dated.get("publication_id")
        language = row.get("publication_language") or entry.get("language")
        frames = tuple(row["frames"])
        posts.append(
            Post(
                post_id=post_id,
                frames=frames,
                outcome=row["outcome"],
                ai=ai,
                cluster=int(publication) if publication is not None else f"post-{post_id}",
                lists=entry.get("lists") or {},
                language=language.split("-")[0].lower() if isinstance(language, str) else None,
                wordcount=entry.get("wordcount") or dated.get("wordcount"),
                inside=True if set(frames) & set(LISTS) else period.contains(dated.get("post_date")),
                ranked_publication=publication is not None and int(publication) in ranked,
            )
        )
    return posts


def counts_toward(post: Post, frame: str) -> bool:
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


def _ai_section(posts: list[Post], weigh: Weigher) -> str:
    rows = ["## How much AI (scored posts)", "", *_header()]
    groups = {f: scored(posts, f) for f in FRAMES}
    rows.append("| Scored posts | " + " | ".join(f"{len(groups[f]):,}" for f in FRAMES) + " |")
    rows.append("| Publications | " + " | ".join(f"{len({p.cluster for p in groups[f]}):,}" for f in FRAMES) + " |")
    measures: tuple[tuple[str, Callable[[Post], float]], ...] = (
        ("Mean AI share of the text", lambda p: p.ai or 0.0),
        ("Posts >=50% AI", lambda p: float((p.ai or 0.0) >= 0.5)),
        ("Posts >=90% AI (essentially AI)", lambda p: float((p.ai or 0.0) >= 0.9)),
        ("Posts between 10% and 90% AI", lambda p: float(0.1 < (p.ai or 0.0) < 0.9)),
        ("Posts <=10% AI (essentially human)", lambda p: float((p.ai or 0.0) <= 0.1)),
    )
    for label, value in measures:
        rows.append(f"| {label} | " + " | ".join(fmt(estimate(groups[f], value, weigh)) for f in FRAMES) + " |")
    return "\n".join(rows)


def _grouped_section(title: str, groups: dict[str, list[Post]], weigh: Weigher, order: list[str] | None = None) -> str:
    rows = [title, "", "| | Scored posts | Publications | Mean AI share | >=50% AI |", "|---|---:|---:|---:|---:|"]
    keys = order or sorted(groups, key=lambda k: estimate(groups[k], lambda p: p.ai or 0.0, weigh)[0], reverse=True)
    for key in keys:
        members = groups.get(key, [])
        if len(members) < MIN_GROUP_POSTS and order is None:
            continue
        if not members:
            continue
        mean = estimate(members, lambda p: p.ai or 0.0, weigh)
        half = estimate(members, lambda p: float((p.ai or 0.0) >= 0.5), weigh)
        rows.append(f"| {key} | {len(members):,} | {len({p.cluster for p in members}):,} | {fmt(mean)} | {fmt(half)} |")
    return "\n".join(rows)


def _category_section(posts: list[Post], weigh: Weigher, name: str) -> str:
    groups: dict[str, list[Post]] = defaultdict(list)
    for post in scored(posts, name):
        groups[post.lists[name]["category"]].append(post)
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


def _opt_out_section(posts: list[Post], weigh: Weigher) -> str:
    rows = [
        "## Detection disabled, by length (eligible posts)",
        "",
        "| Words | " + " | ".join(f"{LABELS[n]} posts | {LABELS[n]} disabled" for n in LISTS) + " |",
        "|---|" + "---:|" * (2 * len(LISTS)),
    ]
    eligible = {
        n: [p for p in posts if counts_toward(p, n) and p.outcome in ELIGIBLE and p.wordcount is not None]
        for n in LISTS
    }
    for lo, hi in LENGTH_BANDS:
        label = f"{lo:,}-{hi - 1:,}" if hi is not None else f"{lo:,}+"
        cells = []
        for n in LISTS:
            band = [p for p in eligible[n] if p.wordcount >= lo and (hi is None or p.wordcount < hi)]  # type: ignore[operator]
            est = fmt(estimate(band, lambda p: float(p.outcome == "disabled"), weigh)) if band else "-"
            cells += [f"{len(band):,}", est]
        rows.append(f"| {label} | " + " | ".join(cells) + " |")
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
        _ai_section(posts, weigh),
        *(_category_section(posts, weigh, n) for n in LISTS),
        _rank_section(posts, weigh),
        *(_language_section(posts, weigh, n) for n in LISTS),
        _opt_out_section(posts, weigh),
    ]
    return "\n\n".join(sections) + "\n"


def summary(data: DataDir) -> dict[str, Any]:
    """A few headline numbers, for scripts."""
    posts = load_posts(data, data.read_period())
    return {f: {"scored": len(scored(posts, f))} for f in FRAMES}
