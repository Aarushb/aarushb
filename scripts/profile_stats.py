"""Draws the two profile stat cards and writes their numbers into the README alt text.

Run by .github/workflows/stats.yml. Needs GITHUB_TOKEN in the environment and nothing
outside the standard library. The contribution total includes private work as an
anonymous count. Everything else is limited to public repositories on purpose.
"""
import json
import os
import re
import urllib.request
from html import escape
from pathlib import Path

LOGIN = "Aarushb"
NAME = "Aarush"
ROOT = Path(__file__).resolve().parent.parent
TOP_LANGUAGES = 6

# Colors follow GitHub's dark theme.
BACKGROUND = "#0d1117"
TITLE = "#58a6ff"
TEXT = "#c9d1d9"
FONT = "Segoe UI, Ubuntu, Helvetica, Arial, sans-serif"

# The public filters are explicit so a run with a broader token gives the same numbers.
QUERY = """
query($login: String!, $cursor: String, $prs: String!, $issues: String!) {
  user(login: $login) {
    contributionsCollection { contributionCalendar { totalContributions } }
    repositoriesContributedTo(privacy: PUBLIC, contributionTypes: [COMMIT, ISSUE, PULL_REQUEST]) { totalCount }
    repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
  prs: search(query: $prs, type: ISSUE) { issueCount }
  issues: search(query: $issues, type: ISSUE) { issueCount }
}
"""


def graphql(variables):
    """Send the stats query to GitHub and return its data, raising on any API error."""
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    # A partial answer would silently publish wrong numbers, so any error stops the run.
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


def collect():
    """Gather the stat rows and the top languages as (name, percent, color) tuples."""
    variables = {
        "login": LOGIN,
        "cursor": None,
        "prs": f"author:{LOGIN} is:pr is:public",
        "issues": f"author:{LOGIN} is:issue is:public",
    }
    stars, sizes, colors = 0, {}, {}
    while True:
        data = graphql(variables)
        repos = data["user"]["repositories"]
        for repo in repos["nodes"]:
            stars += repo["stargazerCount"]
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                sizes[name] = sizes.get(name, 0) + edge["size"]
                colors[name] = edge["node"]["color"] or TEXT
        if not repos["pageInfo"]["hasNextPage"]:
            break
        variables["cursor"] = repos["pageInfo"]["endCursor"]

    user = data["user"]
    rows = [
        ("Contributions in the last year", user["contributionsCollection"]["contributionCalendar"]["totalContributions"]),
        ("Stars earned", stars),
        ("Public pull requests", data["prs"]["issueCount"]),
        ("Public issues", data["issues"]["issueCount"]),
        ("Public repos contributed to", user["repositoriesContributedTo"]["totalCount"]),
    ]
    total = sum(sizes.values())
    top = sorted(sizes, key=sizes.get, reverse=True)[:TOP_LANGUAGES]
    languages = [(name, 100 * sizes[name] / total, colors[name]) for name in top]
    return rows, languages


def card(title, height, body):
    """Wrap card content in the shared SVG frame with a title."""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="420" height="{height}" viewBox="0 0 420 {height}" '
        f'role="img" aria-label="{escape(title)}" font-family="{FONT}">\n'
        f'<rect width="420" height="{height}" rx="6" fill="{BACKGROUND}"/>\n'
        f'<text x="24" y="34" font-size="18" font-weight="600" fill="{TITLE}">{escape(title)}</text>\n'
        f"{body}</svg>\n"
    )


def stats_card(rows):
    """Draw the numbers card, one label and value per line."""
    body = ""
    for index, (label, value) in enumerate(rows):
        y = 68 + index * 26
        body += (
            f'<text x="24" y="{y}" font-size="14" fill="{TEXT}">{escape(label)}</text>\n'
            f'<text x="396" y="{y}" font-size="14" font-weight="700" text-anchor="end" fill="{TEXT}">{value:,}</text>\n'
        )
    return card(f"{NAME}'s GitHub stats", 195, body)


def languages_card(languages):
    """Draw the stacked language bar with a two column legend."""
    shown = sum(percent for _, percent, _ in languages) or 1
    body, x = "", 24.0
    for _, percent, color in languages:
        # The bar is scaled to the shown languages so it always fills its width.
        width = 372 * percent / shown
        body += f'<rect x="{x:.2f}" y="52" width="{width:.2f}" height="10" fill="{color}"/>\n'
        x += width
    for index, (name, percent, color) in enumerate(languages):
        left = 24 + (index % 2) * 190
        y = 92 + (index // 2) * 26
        body += (
            f'<circle cx="{left + 5}" cy="{y - 4}" r="5" fill="{color}"/>\n'
            f'<text x="{left + 18}" y="{y}" font-size="13" fill="{TEXT}">{escape(name)} {percent:.1f}%</text>\n'
        )
    return card("Most used languages", 195, body)


def readme_block(rows, languages):
    """Build the README section whose alt text carries every number on the cards."""
    stats_alt = f"{NAME}'s GitHub stats. " + ". ".join(f"{label}: {value:,}" for label, value in rows) + "."
    langs_alt = (
        "Most used languages in public repositories: "
        + ", ".join(f"{name} {percent:.1f}%" for name, percent, _ in languages)
        + "."
    )
    return (
        '<p align="left">\n'
        f'  <img src="assets/stats.svg" alt="{escape(stats_alt)}" width="48%" />\n'
        f'  <img src="assets/languages.svg" alt="{escape(langs_alt)}" width="48%" />\n'
        "</p>"
    )


def main():
    """Fetch the numbers, then write both cards and the marked README section."""
    rows, languages = collect()
    readme_path = ROOT / "README.md"
    readme = readme_path.read_text(encoding="utf-8")
    pattern = re.compile(r"(<!-- stats:start -->\n).*?(\n<!-- stats:end -->)", re.S)
    if not pattern.search(readme):
        raise SystemExit("README.md is missing the stats:start and stats:end markers")
    block = readme_block(rows, languages)

    (ROOT / "assets").mkdir(exist_ok=True)
    (ROOT / "assets" / "stats.svg").write_text(stats_card(rows), encoding="utf-8", newline="\n")
    (ROOT / "assets" / "languages.svg").write_text(languages_card(languages), encoding="utf-8", newline="\n")
    readme_path.write_text(pattern.sub(lambda m: m[1] + block + m[2], readme), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
