"""Step 1: walk Substack's category rankings and build the two lists.

    GET https://substack.com/api/v1/categories
    GET https://substack.com/api/v1/category/public/<category_id>/paid?page=N   (25 per page)
    GET https://substack.com/api/v1/category/public/<category_id>/all?page=N

``/paid`` is the bestseller ranking shown at substack.com/leaderboard/<slug>
(same publications, same order). ``/all`` is the free ranking (the same list as
``/free``); no web page shows it, but it holds many large publications that are
not bestsellers.

Every publication in either ranking carries ``freeSubscriberCountOrderOfMagnitude``,
the count its page displays ("Over N subscribers", free and paid together),
unless it hides it. From the two rankings, per category:

* **bestsellers**: the top ``LIST_SIZE`` of ``/paid``.
* **most_subscribed**: the top ``LIST_SIZE`` by displayed count, over every
  publication in ``/all`` or ``/paid``. Publications that hide their count are
  left out. Ties (counts are rounded) go to the better ``/all`` position, then
  the better ``/paid`` position, then the lower publication id.

A 400 means a ranking has ended, which is how a shallow category finishes. Any
other failure stops the walk with an error instead of writing a truncated
ranking that looks complete.
"""

import logging
import re
from typing import Any

from substack_pangram import http, store
from substack_pangram.config import LIST_SIZE, RANKING_DELAY_SECONDS, RANKING_DEPTH, DataDir

log = logging.getLogger(__name__)

CATEGORIES_URL = "https://substack.com/api/v1/categories"
CATEGORY_PAGE_URL = "https://substack.com/api/v1/category/public/{category_id}/{variant}"
VARIANTS = ("paid", "all")
LISTS = ("bestsellers", "most_subscribed")


class RankingUnavailable(RuntimeError):
    """A ranking endpoint failed past every retry."""


def _get_json(url: str, params: dict[str, Any] | None = None) -> tuple[int, Any]:
    response = http.get(url, params, delay=RANKING_DELAY_SECONDS, rate_limit_attempts=5, rate_limit_backoff=30.0)
    if response is None:
        raise RankingUnavailable(f"No answer from {url}. Re-run later.")
    if response.status_code == 429:
        raise RankingUnavailable(f"Still rate limited on {url}. Wait a few minutes and re-run.")
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, None


def domain_of(entry: dict[str, Any]) -> str | None:
    """The publication's host: ``base_url`` (custom domains included), else ``<subdomain>.substack.com``."""
    base_url = entry.get("base_url")
    if isinstance(base_url, str) and base_url:
        return base_url.split("://", 1)[-1].rstrip("/")
    subdomain = entry.get("subdomain")
    if isinstance(subdomain, str) and subdomain:
        return f"{subdomain}.substack.com"
    return None


def parse_count(label: Any) -> float | None:
    """``"738K+"`` -> 738000.0; ``"35"`` -> 35.0; a hidden count (``None``) -> ``None``."""
    if not isinstance(label, str):
        return None
    m = re.fullmatch(r"([\d.]+)([KM]?)\+?", label.replace(",", ""))
    return float(m[1]) * {"": 1, "K": 1e3, "M": 1e6}[m[2]] if m else None


def walk_category(category_id: int, category: str, variant: str, depth: int = RANKING_DEPTH) -> list[dict[str, Any]]:
    """One category's ``variant`` ranking, rank 0 first, to ``depth`` or the end of the ranking."""
    rows: list[dict[str, Any]] = []
    rank = page = 0
    while rank < depth:
        url = CATEGORY_PAGE_URL.format(category_id=category_id, variant=variant)
        status, payload = _get_json(url, {"page": page})
        if status == 400:
            break  # the ranking ended
        if status != 200 or not isinstance(payload, dict):
            raise RankingUnavailable(f"{url}?page={page} answered {status}. Re-run later.")
        entries = payload.get("publications") or []
        if not entries:
            break
        for entry in entries:
            if rank >= depth:
                break
            domain = domain_of(entry)
            if isinstance(entry.get("id"), int) and isinstance(entry.get("name"), str) and domain:
                language = entry.get("language")
                label = entry.get("freeSubscriberCountOrderOfMagnitude")
                rows.append(
                    {
                        "category": category,
                        "variant": variant,
                        "rank": rank,
                        "publication_id": entry["id"],
                        "name": entry["name"],
                        "domain": domain,
                        "language": language if isinstance(language, str) else None,
                        "subscriber_label": label if isinstance(label, str) else None,
                    }
                )
            rank += 1
        if not payload.get("more"):
            break
        page += 1
    return rows


def build_lists(rankings: list[dict[str, Any]], size: int = LIST_SIZE) -> list[dict[str, Any]]:
    """One row per (list, category, rank) from the walked rankings (see the module docstring)."""
    by_category: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for row in rankings:
        by_category.setdefault(row["category"], {v: [] for v in VARIANTS})[row["variant"]].append(row)

    out: list[dict[str, Any]] = []
    for ranked in by_category.values():
        paid = sorted(ranked["paid"], key=lambda r: r["rank"])
        every = sorted(ranked["all"], key=lambda r: r["rank"])
        out += [_list_row("bestsellers", rank, r) for rank, r in enumerate(paid[:size])]

        pos_all = {r["publication_id"]: r["rank"] for r in every}
        pos_paid = {r["publication_id"]: r["rank"] for r in paid}
        universe: dict[int, dict[str, Any]] = {}
        for r in every + paid:
            universe.setdefault(r["publication_id"], r)
        counted = [r for r in universe.values() if parse_count(r["subscriber_label"]) is not None]
        counted.sort(
            key=lambda r: (
                -parse_count(r["subscriber_label"]),  # type: ignore[operator]
                pos_all.get(r["publication_id"], 10**6),
                pos_paid.get(r["publication_id"], 10**6),
                r["publication_id"],
            )
        )
        out += [_list_row("most_subscribed", rank, r) for rank, r in enumerate(counted[:size])]
    return out


def _list_row(name: str, rank: int, r: dict[str, Any]) -> dict[str, Any]:
    return {
        "list": name,
        "category": r["category"],
        "rank": rank,
        "publication_id": r["publication_id"],
        "name": r["name"],
        "domain": r["domain"],
        "language": r["language"],
        "subscriber_label": r["subscriber_label"],
        "subscribers": parse_count(r["subscriber_label"]),
    }


def listed_publications(lists: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per publication on either list, with where it stands on each (``lists``)."""
    out: dict[int, dict[str, Any]] = {}
    for row in lists:
        entry = out.setdefault(
            row["publication_id"],
            {k: row[k] for k in ("publication_id", "name", "domain", "language", "subscribers")} | {"lists": {}},
        )
        # A publication listed in several categories keeps its best rank on each list.
        placed = entry["lists"].get(row["list"])
        if placed is None or row["rank"] < placed["rank"]:
            entry["lists"][row["list"]] = {"category": row["category"], "rank": row["rank"]}
    return list(out.values())


def walk_rankings(data: DataDir, depth: int = RANKING_DEPTH, size: int = LIST_SIZE) -> int:
    """Walk both rankings of every leaderboard category, then build the lists.

    Writes ``rankings.jsonl``, ``lists.jsonl`` and ``publications.jsonl``.

    Returns:
        The number of listed publications.
    """
    status, categories = _get_json(CATEGORIES_URL)
    if status != 200 or not isinstance(categories, list):
        raise RankingUnavailable(f"The categories endpoint answered {status}.")

    rows: list[dict[str, Any]] = []
    for category in categories:
        if not isinstance(category, dict) or category.get("leaderboard_enabled") is not True:
            continue
        if not isinstance(category.get("id"), int) or not isinstance(category.get("name"), str):
            continue
        for variant in VARIANTS:
            walked = walk_category(category["id"], category["name"], variant, depth)
            log.info("%s /%s: %d publications", category["name"], variant, len(walked))
            rows.extend(walked)
    store.write(data.rankings_file, rows)
    return write_lists(data, size)


def write_lists(data: DataDir, size: int = LIST_SIZE) -> int:
    """Build the two lists from ``rankings.jsonl`` (no requests). Returns the number of listed publications."""
    rankings = store.read(data.rankings_file)
    if not rankings:
        raise SystemExit(f"No {data.rankings_file}: run 'substack-pangram rankings' first.")
    lists = build_lists(rankings, size)
    publications = listed_publications(lists)
    store.write(data.lists_file, lists)
    store.write(data.publications_file, publications)
    both = sum(1 for p in publications if len(p["lists"]) == 2)
    sizes = {n: sum(1 for p in publications if n in p["lists"]) for n in LISTS}
    log.info(
        "Lists: %d bestsellers, %d most-subscribed, %d on both: %d publications",
        sizes["bestsellers"],
        sizes["most_subscribed"],
        both,
        len(publications),
    )
    return len(publications)


def listed(data: DataDir) -> list[dict[str, Any]]:
    """The listed publications, one row each."""
    return store.read(data.publications_file)


def ranked_ids(data: DataDir) -> set[int]:
    """Every publication found in any walked ranking: the part of Substack the random sample sets aside."""
    return {r["publication_id"] for r in store.read(data.rankings_file)} | {
        r["publication_id"] for r in store.read(data.publications_file)
    }
