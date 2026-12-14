#!/usr/bin/env python3
"""Render the GitHub stats cards for this profile README.

Runs in GitHub Actions with the built-in GITHUB_TOKEN; no personal access
token is needed. Only public activity is counted:

* repositories are queried with ``privacy: PUBLIC`` and checked again with
  ``isPrivate`` before they are used;
* search queries carry ``is:public``;
* repository names are never written to the cards.

The contribution calendar is the same one GitHub shows on the profile page
to every visitor, so it holds private contribution counts only when the
profile owner has chosen to show them there.

Usage: python3 scripts/github_stats.py <user> <output-dir>
Standard library only.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.github.com"

# Colours follow the icon family of the projects: anthracite / light grey
# plus muted accents, no bright colours.
THEMES = {
    "light": {
        "bg": "#FFFFFF",
        "border": "#D8DEE4",
        "title": "#36414C",
        "text": "#36414C",
        "muted": "#6A737D",
        "icon": "#8A949E",
        "track": "#EBEEF1",
        "heat": ["#EBEEF1", "#C3DCD8", "#8FBDB6", "#5A9A92", "#357670"],
        "accent": "#357670",
        "langs": ["#357670", "#946B1E", "#7A5C80", "#A0583E", "#3C6A8A", "#5A7A4C"],
        "other": "#8A949E",
    },
    "dark": {
        "bg": "#0D1117",
        "border": "#30363D",
        "title": "#CDD4DB",
        "text": "#CDD4DB",
        "muted": "#8B949E",
        "icon": "#6F7983",
        "track": "#21262D",
        "heat": ["#161B22", "#1F3A38", "#2E5F5A", "#4F8F87", "#86BEB6"],
        "accent": "#86BEB6",
        "langs": ["#86BEB6", "#D6B26A", "#C2A7C7", "#D9A189", "#93B8D2", "#A8C295"],
        "other": "#6F7983",
    },
}

FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"
WIDTH = 400
HEIGHT = 250

# Octicon-style 16 px icon paths (MIT, github/octicons).
ICONS = {
    "star": "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z",
    "repo": "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z",
    "graph": "M1.5 1.75V13.5h13.75a.75.75 0 0 1 0 1.5H.75a.75.75 0 0 1-.75-.75V1.75a.75.75 0 0 1 1.5 0Zm14.28 2.53-5.25 5.25a.75.75 0 0 1-1.06 0L7 7.06 4.28 9.78a.751.751 0 0 1-1.042-.018.751.751 0 0 1-.018-1.042l3.25-3.25a.75.75 0 0 1 1.06 0L10 7.94l4.72-4.72a.751.751 0 0 1 1.042.018.751.751 0 0 1 .018 1.042Z",
    "commit": "M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z",
    "pr": "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354ZM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Z",
    "merge": "M5.45 5.154A4.25 4.25 0 0 0 9.25 7.5h1.378a2.251 2.251 0 1 1 0 1.5H9.25A5.734 5.734 0 0 1 5 7.123v3.505a2.25 2.25 0 1 1-1.5 0V5.372a2.25 2.25 0 1 1 1.95-.218ZM4.25 13.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm8.5-4.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5ZM5 3.25a.75.75 0 1 0 0 .005V3.25Z",
    "issue": "M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z",
    "discussion": "M1.75 1h8.5c.966 0 1.75.784 1.75 1.75v5.5A1.75 1.75 0 0 1 10.25 10H7.061l-2.574 2.573A1.458 1.458 0 0 1 2 11.543V10h-.25A1.75 1.75 0 0 1 0 8.25v-5.5C0 1.784.784 1 1.75 1ZM1.5 2.75v5.5c0 .138.112.25.25.25h1a.75.75 0 0 1 .75.75v2.19l2.72-2.72a.749.749 0 0 1 .53-.22h3.5a.25.25 0 0 0 .25-.25v-5.5a.25.25 0 0 0-.25-.25h-8.5a.25.25 0 0 0-.25.25Zm13 2a.25.25 0 0 0-.25-.25h-.5a.75.75 0 0 1 0-1.5h.5c.966 0 1.75.784 1.75 1.75v5.5A1.75 1.75 0 0 1 14.25 12H14v1.543a1.458 1.458 0 0 1-2.487 1.03L9.22 12.28a.749.749 0 0 1 1.06-1.06l2.22 2.22v-2.19a.75.75 0 0 1 .75-.75h1a.25.25 0 0 0 .25-.25Z",
}


# --------------------------------------------------------------------------
# GitHub API
# --------------------------------------------------------------------------


def _request(url: str, body: dict | None = None) -> dict:
    token = os.environ.get("GITHUB_TOKEN", "")
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "profile-stats-script",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(4):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            # Retry on rate limits and server hiccups; never echo headers.
            if err.code in (403, 429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(10 * (attempt + 1))
                continue
            raise SystemExit(f"GitHub API error {err.code} for {url.split('?')[0]}") from None
    raise SystemExit("GitHub API unreachable")


def graphql(query: str, **variables) -> dict:
    result = _request(f"{API}/graphql", {"query": query, "variables": variables})
    if result.get("errors"):
        messages = "; ".join(e.get("message", "?") for e in result["errors"])
        raise SystemExit(f"GraphQL error: {messages}")
    return result["data"]


def search_count(kind: str, query: str) -> int:
    url = f"{API}/search/{kind}?" + urllib.parse.urlencode({"q": query, "per_page": 1})
    count = int(_request(url)["total_count"])
    time.sleep(2)  # stay far below the search rate limit
    return count


REPOS_QUERY = """
query($login: String!, $cursor: String) {
  user(login: $login) {
    createdAt
    repositories(first: 50, after: $cursor, ownerAffiliations: OWNER,
                 privacy: PUBLIC, isFork: false) {
      pageInfo { hasNextPage endCursor }
      nodes {
        isPrivate
        isFork
        stargazerCount
        languages(first: 25, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name } }
        }
      }
    }
  }
}
"""

YEAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      totalCommitContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

DISCUSSIONS_QUERY = """
query($q: String!) {
  search(type: DISCUSSION, query: $q, first: 1) { discussionCount }
}
"""


def collect(login: str, now: dt.datetime) -> dict:
    stars = 0
    repos = 0
    languages: dict[str, int] = {}
    cursor = None
    created = None
    while True:
        user = graphql(REPOS_QUERY, login=login, cursor=cursor)["user"]
        created = user["createdAt"]
        page = user["repositories"]
        for repo in page["nodes"]:
            # Belt and braces: never count anything that is not public.
            if repo["isPrivate"] or repo["isFork"]:
                continue
            repos += 1
            stars += repo["stargazerCount"]
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                languages[name] = languages.get(name, 0) + edge["size"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    # Contribution calendar, one year per query, from account creation to now.
    days: dict[str, int] = {}
    this_year = {"contributions": 0, "commits": 0}
    first_year = int(created[:4])
    for year in range(first_year, now.year + 1):
        start = dt.datetime(year, 1, 1, tzinfo=dt.timezone.utc)
        end = min(dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc), now)
        coll = graphql(
            YEAR_QUERY, login=login, **{"from": start.isoformat(), "to": end.isoformat()}
        )["user"]["contributionsCollection"]
        for week in coll["contributionCalendar"]["weeks"]:
            for day in week["contributionDays"]:
                if day["date"].startswith(str(year)):
                    days[day["date"]] = day["contributionCount"]
        if year == now.year:
            this_year["contributions"] = coll["contributionCalendar"]["totalContributions"]
            this_year["commits"] = coll["totalCommitContributions"]

    base = f"author:{login} is:public"
    prs = search_count("issues", f"{base} type:pr")
    merged_upstream = search_count("issues", f"{base} type:pr is:merged -user:{login}")
    issues = search_count("issues", f"{base} type:issue")
    discussions = graphql(DISCUSSIONS_QUERY, q=f"{base}")["search"]["discussionCount"]

    return {
        "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "year": now.year,
        "stars": stars,
        "public_repos": repos,
        "contributions_year": this_year["contributions"],
        "commits_year": this_year["commits"],
        "pull_requests": prs,
        "merged_upstream": merged_upstream,
        "issues": issues,
        "discussions": discussions,
        "languages": languages,
        "days": days,
    }


# --------------------------------------------------------------------------
# Streaks
# --------------------------------------------------------------------------


def streaks(days: dict[str, int], today: dt.date) -> dict:
    longest = run = 0
    longest_end = None
    day = min((dt.date.fromisoformat(d) for d in days), default=today)
    while day <= today:
        if days.get(day.isoformat(), 0) > 0:
            run += 1
            if run > longest:
                longest, longest_end = run, day
        else:
            run = 0
        day += dt.timedelta(days=1)
    # The current streak may end yesterday: today is not over yet.
    current = 0
    day = today if days.get(today.isoformat(), 0) > 0 else today - dt.timedelta(days=1)
    while days.get(day.isoformat(), 0) > 0:
        current += 1
        day -= dt.timedelta(days=1)
    year_days = [v for k, v in days.items() if k.startswith(str(today.year))]
    return {
        "current": current,
        "longest": longest,
        "longest_end": longest_end.isoformat() if longest_end else None,
        "active_days_year": sum(1 for v in year_days if v > 0),
        "total": sum(days.values()),
    }


# --------------------------------------------------------------------------
# SVG rendering
# --------------------------------------------------------------------------


def fmt(value: int) -> str:
    return f"{value:,}"


def card(theme: str, title: str, desc: str, body: str, height: int = HEIGHT) -> str:
    t = THEMES[theme]
    title_e = html.escape(title)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{height}" viewBox="0 0 {WIDTH} {height}" role="img" aria-labelledby="t d">
<title id="t">{title_e}</title>
<desc id="d">{html.escape(desc)}</desc>
<style>
  text {{ font-family: {FONT}; }}
  .title {{ font-size: 16px; font-weight: 600; fill: {t['title']}; }}
  .label {{ font-size: 13px; fill: {t['text']}; }}
  .value {{ font-size: 13px; font-weight: 600; fill: {t['text']}; }}
  .muted {{ font-size: 11px; fill: {t['muted']}; }}
  .big {{ font-size: 24px; font-weight: 600; fill: {t['title']}; }}
</style>
<rect x="0.5" y="0.5" width="{WIDTH - 1}" height="{height - 1}" rx="6" fill="{t['bg']}" stroke="{t['border']}"/>
<text x="24" y="36" class="title">{title_e}</text>
{body}
</svg>
"""


def overview_svg(theme: str, s: dict) -> str:
    t = THEMES[theme]
    rows = [
        ("star", "Stars on my public repositories", s["stars"]),
        ("repo", "Public repositories", s["public_repos"]),
        ("graph", f"Contributions in {s['year']}", s["contributions_year"]),
        ("commit", f"Commits in {s['year']}", s["commits_year"]),
        ("pr", "Pull requests opened", s["pull_requests"]),
        ("merge", "Merged in other projects", s["merged_upstream"]),
        ("issue", "Issues opened", s["issues"]),
        ("discussion", "Discussions started", s["discussions"]),
    ]
    parts = []
    y = 62
    for icon, label, value in rows:
        parts.append(
            f'<g transform="translate(24,{y})"><path transform="translate(0,-12) scale(0.875)" d="{ICONS[icon]}" fill="{t["icon"]}"/>'
            f'<text x="26" y="0" class="label">{html.escape(label)}</text>'
            f'<text x="{WIDTH - 48}" y="0" class="value" text-anchor="end">{fmt(value)}</text></g>'
        )
        y += 22
    parts.append(
        f'<text x="24" y="{HEIGHT - 12}" class="muted">Public data only, as on my GitHub profile · updated {s["generated"][:10]}</text>'
    )
    desc = "; ".join(f"{label}: {value}" for _, label, value in rows)
    return card(theme, "GitHub stats", desc, "\n".join(parts))


def languages_svg(theme: str, s: dict) -> str:
    t = THEMES[theme]
    langs = sorted(s["languages"].items(), key=lambda kv: kv[1], reverse=True)
    total = sum(v for _, v in langs) or 1
    top = langs[:6]
    rest = sum(v for _, v in langs[6:])
    items = [(name, size, t["langs"][i]) for i, (name, size) in enumerate(top)]
    if rest:
        items.append(("Other", rest, t["other"]))
    parts = []
    # Stacked bar
    bar_w = WIDTH - 48
    x = 24.0
    parts.append(f'<clipPath id="bar"><rect x="24" y="56" width="{bar_w}" height="10" rx="5"/></clipPath>')
    parts.append('<g clip-path="url(#bar)">')
    for _, size, colour in items:
        w = bar_w * size / total
        parts.append(f'<rect x="{x:.2f}" y="56" width="{w + 0.5:.2f}" height="10" fill="{colour}"/>')
        x += w
    parts.append("</g>")
    # Two-column legend
    for i, (name, size, colour) in enumerate(items):
        col, row = divmod(i, 4)
        lx = 24 + col * 180
        ly = 98 + row * 28
        pct = 100 * size / total
        parts.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{colour}"/>'
            f'<text x="{lx + 18}" y="{ly}" class="label">{html.escape(name)}</text>'
            f'<text x="{lx + 160}" y="{ly}" class="value" text-anchor="end">{pct:.1f}%</text>'
        )
    parts.append(
        f'<text x="24" y="{HEIGHT - 12}" class="muted">By code size in my public, non-forked repositories</text>'
    )
    desc = "; ".join(f"{n}: {100 * v / total:.1f}%" for n, v, _ in items)
    return card(theme, "Most used languages", desc, "\n".join(parts))


def streak_svg(theme: str, s: dict, st: dict, today: dt.date) -> str:
    t = THEMES[theme]
    parts = []
    stats = [
        (st["current"], "day" if st["current"] == 1 else "days", "Current streak"),
        (st["longest"], "day" if st["longest"] == 1 else "days", "Longest streak"),
        (st["active_days_year"], "days", f"Active in {today.year}"),
    ]
    for i, (value, unit, label) in enumerate(stats):
        cx = 24 + i * 120
        parts.append(
            f'<text x="{cx}" y="78" class="big">{fmt(value)}<tspan class="muted" dx="4">{unit}</tspan></text>'
            f'<text x="{cx}" y="98" class="muted">{html.escape(label)}</text>'
        )
    # Heatmap of the last 26 weeks, weeks start on Sunday like on GitHub.
    weeks = 26
    cell, gap = 11, 3
    start = today - dt.timedelta(days=(today.weekday() + 1) % 7) - dt.timedelta(weeks=weeks - 1)
    counts = [v for v in s["days"].values() if v > 0]
    counts.sort()

    def level(n: int) -> int:
        if n <= 0 or not counts:
            return 0
        # Quartiles of the non-zero days, like the GitHub calendar.
        for i, q in enumerate((0.25, 0.5, 0.75), start=1):
            if n <= counts[min(len(counts) - 1, int(q * len(counts)))]:
                return i
        return 4

    grid_x = 24 + (WIDTH - 48 - (weeks * (cell + gap) - gap)) / 2
    for w in range(weeks):
        for d in range(7):
            day = start + dt.timedelta(days=w * 7 + d)
            if day > today:
                continue
            n = s["days"].get(day.isoformat(), 0)
            parts.append(
                f'<rect x="{grid_x + w * (cell + gap):.1f}" y="{116 + d * (cell + gap)}" width="{cell}" height="{cell}" rx="2" fill="{t["heat"][level(n)]}"/>'
            )
    parts.append(
        f'<text x="24" y="{HEIGHT - 12}" class="muted">Last 26 weeks · as shown on my profile</text>'
    )
    desc = f"Current streak {st['current']} days; longest streak {st['longest']} days; active on {st['active_days_year']} days in {today.year}"
    return card(theme, "Contribution streak", desc, "\n".join(parts))


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    login, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    stats = collect(login, now)
    st = streaks(stats["days"], now.date())
    for theme in THEMES:
        (out / f"stats-overview-{theme}.svg").write_text(overview_svg(theme, stats))
        (out / f"stats-languages-{theme}.svg").write_text(languages_svg(theme, stats))
        (out / f"stats-streak-{theme}.svg").write_text(streak_svg(theme, stats, st, now.date()))
    summary = {k: v for k, v in stats.items() if k != "days"}
    summary["streak"] = st
    (out / "stats.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in summary.items() if k != "languages"}, indent=2))


if __name__ == "__main__":
    main()
