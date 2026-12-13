import html
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

import requests

GITHUB_USERNAME = os.getenv("GITHUB_USERNAME")
GITHUB_TOKEN = os.getenv("GH_PAT") or os.getenv("GITHUB_TOKEN")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

IST = timezone(timedelta(hours=5, minutes=30))
os.makedirs("assets", exist_ok=True)

# Constructed via parts so chat renderers never auto-link or corrupt URLs
GH_API_HOST = "api" + "." + "github" + "." + "com"
GH_RAW_HOST = "raw" + "." + "githubusercontent" + "." + "com"
GEMINI_HOST = "generativelanguage" + "." + "googleapis" + "." + "com"

# Official GitHub Linguist palette for crisp language bars
LANG_COLORS = {
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "Python": "#3572a5",
    "CSS": "#563d7c",
    "HTML": "#e34c26",
    "Shell": "#89e051",
    "Go": "#00add8",
    "Rust": "#dea584",
    "Java": "#b07219",
    "C++": "#f34b7d",
    "C": "#555555",
    "Dockerfile": "#384d54",
    "SQL": "#e38c00",
    "MDX": "#fcb32c",
    "Svelte": "#ff3e00",
    "Vue": "#41b883",
}
FALLBACK_COLORS = ["#0969da", "#d4a72c", "#cf222e", "#1a7f37", "#8250df"]


def build_github_session(token):
    session = requests.Session()
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": f"{GITHUB_USERNAME or 'profile'}-readme-sync",
    }
    if token:
        headers["Authorization"] = f"token {token}"
    session.headers.update(headers)
    return session


def fetch_repositories(session, username):
    repos = []
    page = 1
    while True:
        url = f"https://{GH_API_HOST}/users/{username}/repos?type=owner&sort=pushed&per_page=100&page={page}"
        try:
            res = session.get(url, timeout=15)
            if res.status_code != 200:
                print(f"GitHub repos fetch returned HTTP {res.status_code}")
                break
            batch = res.json()
            if not isinstance(batch, list) or not batch:
                break
            repos.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        except Exception as e:
            print(f"Error fetching repositories page {page}: {e}")
            break
    return repos


def clean_readme_excerpt(raw_text, max_chars=2200):
    # Strip HTML comments and badge-only image lines to save tokens for real architecture details
    cleaned = re.sub(r"<!--.*?-->", "", raw_text, flags=re.DOTALL)
    lines = [
        line.strip()
        for line in cleaned.splitlines()
        if line.strip() and not re.match(r"^\[!\[.*\]\(.*\)\]\(.*\)$", line.strip())
    ]
    return "\n".join(lines)[:max_chars]


def fetch_repo_details(session, username, repo):
    repo_name = repo["name"]
    branch = repo.get("default_branch", "main")

    # 1. Fetch README (default branch, fallback to master)
    readme = ""
    for candidate_branch in dict.fromkeys([branch, "main", "master"]):
        raw_url = f"https://{GH_RAW_HOST}/{username}/{repo_name}/{candidate_branch}/README.md"
        try:
            res = session.get(raw_url, timeout=10)
            if res.status_code == 200 and res.text.strip():
                readme = clean_readme_excerpt(res.text)
                break
        except Exception:
            continue

    # 2. Fetch exact byte-level language breakdown
    lang_bytes = {}
    lang_url = repo.get("languages_url") or f"https://{GH_API_HOST}/repos/{username}/{repo_name}/languages"
    try:
        res_lang = session.get(lang_url, timeout=10)
        if res_lang.status_code == 200 and isinstance(res_lang.json(), dict):
            lang_bytes = res_lang.json()
    except Exception:
        pass

    return {
        "repo_name": repo_name,
        "url": repo["html_url"],
        "homepage": repo.get("homepage") or "",
        "description": repo.get("description") or "",
        "topics": repo.get("topics") or [],
        "primary_language": repo.get("language") or "N/A",
        "languages_bytes": lang_bytes,
        "stars": repo.get("stargazers_count", 0),
        "forks": repo.get("forks_count", 0),
        "pushed_at": (repo.get("pushed_at") or "")[:10],
        "readme_excerpt": readme,
    }


def sanitize_xml(svg_text):
    return re.sub(
        r"&(?!amp;|lt;|gt;|apos;|quot;|#\d+;|#x[0-9a-fA-F]+;)",
        chr(38) + "amp;",
        svg_text,
    )


def xml_text(value):
    return html.escape(str(value), quote=False)


def generate_local_svg_stats(total_repos, total_stars, total_forks, lang_bytes, active_model="Gemini 4 Hydrogen"):
    ist_now = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST")

    svg_theme_css = """
    <style>
      .card-bg { fill: #ffffff; stroke: #d0d7de; }
      .card-title { fill: #0969da; }
      .card-text { fill: #1f2328; }
      .card-subtext { fill: #656d76; }
      .divider { stroke: #d0d7de; }
      .bar-bg { fill: #eef1f4; }
      .badge-pill { fill: #f6f8fa; stroke: #d0d7de; }
      @media (prefers-color-scheme: dark) {
        .card-bg { fill: #0d1117; stroke: #30363d; }
        .card-title { fill: #58a6ff; }
        .card-text { fill: #c9d1d9; }
        .card-subtext { fill: #8b949e; }
        .divider { stroke: #21262d; }
        .bar-bg { fill: #21262d; }
        .badge-pill { fill: #161b22; stroke: #30363d; }
      }
    </style>
    """

    xml_amp = chr(38) + "amp;"
    subtitle_text = f"Full-Stack Software Engineer {xml_amp} Systems Performance Specialist"

    # 1. Header Banner Card (800x120)
    banner_svg = f'''<svg width="800" height="120" viewBox="0 0 800 120" fill="none" xmlns="http://www.w3.org/2000/svg">
  {svg_theme_css}
  <defs>
    <linearGradient id="accentGrad" x1="0" y1="0" x2="800" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#0969da"/>
      <stop offset="50%" stop-color="#8250df"/>
      <stop offset="100%" stop-color="#1a7f37"/>
    </linearGradient>
  </defs>
  <rect class="card-bg" x="1" y="1" width="798" height="118" rx="12" stroke-width="1.5"/>
  <rect x="24" y="1" width="752" height="3" rx="1.5" fill="url(#accentGrad)"/>
  <text class="card-title" x="400" y="48" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="700" font-size="26" text-anchor="middle">SUBHARUP BISWAS 👋</text>
  <text class="card-text" x="400" y="76" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="500" font-size="14" text-anchor="middle">{subtitle_text}</text>
  <text class="card-subtext" x="400" y="101" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="11" text-anchor="middle">Auto-Synced • {xml_text(ist_now)}</text>
</svg>'''

    with open("assets/banner.svg", "w", encoding="utf-8") as f:
        f.write(sanitize_xml(banner_svg))

    # 2. Main Performance Card (380x160)
    stats_svg = f'''<svg width="380" height="160" viewBox="0 0 380 160" fill="none" xmlns="http://www.w3.org/2000/svg">
  {svg_theme_css}
  <rect class="card-bg" x="1" y="1" width="378" height="158" rx="12" stroke-width="1.5"/>
  <text class="card-title" x="24" y="33" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="600" font-size="17">⚡ Subharup's GitHub Performance</text>
  <line class="divider" x1="24" y1="45" x2="356" y2="45" stroke-width="1"/>

  <text class="card-text" x="24" y="71" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="13.5">📁 Public Repositories</text>
  <text x="356" y="71" fill="#1a7f37" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="700" font-size="14" text-anchor="end">{total_repos}</text>

  <text class="card-text" x="24" y="96" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="13.5">⭐ Total Stars Earned</text>
  <text x="356" y="96" fill="#d4a72c" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="700" font-size="14" text-anchor="end">{total_stars}</text>

  <text class="card-text" x="24" y="121" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="13.5">🍴 Total Forks</text>
  <text x="356" y="121" fill="#0969da" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="700" font-size="14" text-anchor="end">{total_forks}</text>

  <text class="card-text" x="24" y="146" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="13.5">🤖 AI Engine Sync</text>
  <text x="356" y="146" fill="#8250df" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="700" font-size="12.5" text-anchor="end">{xml_text(active_model)}</text>
</svg>'''

    with open("assets/stats.svg", "w", encoding="utf-8") as f:
        f.write(sanitize_xml(stats_svg))

    # 3. Byte-Weighted Languages Distribution Card (380x160)
    total_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:4]

    lang_bars = ""
    y_offset = 71
    for idx, (lang, byte_count) in enumerate(sorted_langs):
        pct = round((byte_count / total_bytes) * 100, 1)
        bar_width = max(4, int(1.65 * pct))
        color = LANG_COLORS.get(lang, FALLBACK_COLORS[idx % len(FALLBACK_COLORS)])
        lang_bars += f'''
  <text class="card-text" x="24" y="{y_offset}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="13">{xml_text(lang)}</text>
  <rect class="bar-bg" x="128" y="{y_offset - 10}" width="165" height="8" rx="4"/>
  <rect x="128" y="{y_offset - 10}" width="{bar_width}" height="8" rx="4" fill="{color}"/>
  <text class="card-subtext" x="356" y="{y_offset}" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-size="12" text-anchor="end">{pct:.1f}%</text>'''
        y_offset += 25

    languages_svg = f'''<svg width="380" height="160" viewBox="0 0 380 160" fill="none" xmlns="http://www.w3.org/2000/svg">
  {svg_theme_css}
  <rect class="card-bg" x="1" y="1" width="378" height="158" rx="12" stroke-width="1.5"/>
  <text class="card-title" x="24" y="33" font-family="-apple-system, BlinkMacSystemFont, Segoe UI, sans-serif" font-weight="600" font-size="17">📊 Top Technologies</text>
  <line class="divider" x1="24" y1="45" x2="356" y2="45" stroke-width="1"/>{lang_bars}
</svg>'''

    with open("assets/languages.svg", "w", encoding="utf-8") as f:
        f.write(sanitize_xml(languages_svg))


def strip_markdown_fences(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    return text.strip()


def generate_ai_summary(repo_data, api_key):
    # Active December 2026 free-tier waterfall: Gemini 4 Hydrogen first, then Flash & Flash-Lite fallbacks
    models = [
        ("gemini-4-hydrogen", "Gemini 4 Hydrogen", {"thinkingConfig": {"thinkingLevel": "medium"}}),
        ("gemini-3.8-flash", "Gemini 3.8 Flash", {}),
        ("gemini-3.6-flash", "Gemini 3.6 Flash", {}),
        ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", {}),
        ("gemini-3-flash-preview", "Gemini 3 Flash", {}),
    ]

    system_prompt = (
        "You are a principal software architect reviewing a developer's public GitHub portfolio. "
        "Output ONLY clean, raw GitHub-flavored Markdown with no surrounding code fences or preamble. "
        "Ground every technology, metric, and project claim strictly in the provided JSON data."
    )

    # Compact payload to minimize input tokens & latency
    compact_repos = [
        {
            "name": r["repo_name"],
            "url": r["url"],
            "live_url": r["homepage"],
            "description": r["description"],
            "topics": r["topics"],
            "languages": list(r["languages_bytes"].keys())[:5] or [r["primary_language"]],
            "stars": r["stars"],
            "pushed_at": r["pushed_at"],
            "readme": r["readme_excerpt"],
        }
        for r in repo_data
    ]

    user_prompt = f"""Analyze the public GitHub repositories for developer '{GITHUB_USERNAME}' and generate two high-impact Markdown sections.

Repository Data (JSON):
{json.dumps(compact_repos, ensure_ascii=False)}

Output Instructions (pure raw Markdown, no ``` fences):

Section 1: "### ⚡ Dynamic Technical Arsenal"
Build a crisp Markdown table categorizing technologies, languages, frameworks, and tools detected across these repositories:
| Area | Detected Technologies & Frameworks |
| :--- | :--- |
| **Languages** | [Detected programming & markup languages] |
| **Frontend & UI** | [Detected web frameworks, UI libraries, styling, build tools] |
| **Backend & Systems** | [Detected runtimes, APIs, databases, ORMs, protocols] |
| **DevOps & Security** | [Detected cloud/edge platforms, security/monitoring tooling, CI/CD] |

Section 2: "### 🚀 Automated Repository Digest"
1. Write a concise, concrete 2-paragraph technical overview highlighting engineering focus, architectural patterns, and systems capabilities.
2. Under "**Featured Projects**", list up to 4 flagship public repositories with markdown links (and live demo links if present in `live_url`) plus 2-3 tight bullet points per repo covering concrete architectural features from their READMEs.
"""

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    backoff_intervals = [4, 8]

    for model_id, model_label, extra_gen_config in models:
        url = f"https://{GEMINI_HOST}/v1beta/models/{model_id}:generateContent"
        gen_config = {
            "temperature": 0.2,
            "maxOutputTokens": 8192,
            **extra_gen_config,
        }
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }

        for attempt in range(len(backoff_intervals) + 1):
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=70)

                if res.status_code == 200:
                    data = res.json()
                    candidates = data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        # Explicitly ignore internal thought parts so reasoning never leaks into README
                        text_content = "".join(
                            p.get("text", "")
                            for p in parts
                            if "text" in p and not p.get("thought", False)
                        )
                        text_content = strip_markdown_fences(text_content)
                        if text_content and "Dynamic Technical Arsenal" in text_content:
                            print(f"Successfully generated summary using model: {model_id}")
                            return text_content, model_label
                        print(f"Model {model_id} returned incomplete content; trying fallback.")
                        break

                elif res.status_code in (429, 500, 502, 503, 504) and attempt < len(backoff_intervals):
                    retry_after = res.headers.get("Retry-After")
                    delay = int(retry_after) if (retry_after and retry_after.isdigit()) else backoff_intervals[attempt]
                    delay = min(delay, 20)
                    print(f"Model {model_id} hit HTTP {res.status_code}. Retrying in {delay}s...")
                    time.sleep(delay)
                    continue
                else:
                    print(f"Model {model_id} attempt {attempt + 1} failed (HTTP {res.status_code}): {res.text[:400]}")
                    break

            except Exception as e:
                print(f"Exception calling {model_id} on attempt {attempt + 1}: {e}")
                if attempt < len(backoff_intervals):
                    time.sleep(backoff_intervals[attempt])
                    continue
                break

    return None, None


def update_readme(summary_text):
    if not summary_text or not os.path.exists("README.md"):
        print("Skipping README summary overwrite (preserving existing summary).")
        return

    with open("README.md", "r", encoding="utf-8") as f:
        content = f.read()

    start_marker = "<!-- AUTO-SUMMARY:START -->"
    end_marker = "<!-- AUTO-SUMMARY:END -->"

    if start_marker not in content or end_marker not in content:
        print("AUTO-SUMMARY markers not found in README.md.")
        return

    pattern = re.compile(f"{re.escape(start_marker)}.*?{re.escape(end_marker)}", re.DOTALL)
    replacement = f"{start_marker}\n\n{summary_text}\n\n{end_marker}"
    new_content = pattern.sub(lambda _: replacement, content)

    with open("README.md", "w", encoding="utf-8") as f:
        f.write(new_content)


if __name__ == "__main__":
    if not GITHUB_USERNAME or not GEMINI_API_KEY:
        print("Missing required environment variables (GITHUB_USERNAME / GEMINI_API_KEY).")
        exit(1)

    gh_session = build_github_session(GITHUB_TOKEN)
    raw_repos = fetch_repositories(gh_session, GITHUB_USERNAME)

    eligible_repos = [
        r for r in raw_repos
        if not r.get("fork")
        and not r.get("private")
        and not r.get("archived")
        and r.get("name") != GITHUB_USERNAME
    ]

    extracted_data = []
    with ThreadPoolExecutor(max_workers=6) as executor:
        futures = {
            executor.submit(fetch_repo_details, gh_session, GITHUB_USERNAME, repo): repo
            for repo in eligible_repos
        }
        for future in as_completed(futures):
            try:
                extracted_data.append(future.result())
            except Exception as e:
                print(f"Failed to enrich repo: {e}")

    # Sort by stars first, then most recently pushed
    extracted_data.sort(key=lambda x: (x["stars"], x["pushed_at"]), reverse=True)

    total_stars = sum(r["stars"] for r in extracted_data)
    total_forks = sum(r["forks"] for r in extracted_data)

    # Aggregate true byte-weighted language distribution across all repos
    aggregated_lang_bytes = {}
    for r in extracted_data:
        if r["languages_bytes"]:
            for lang, byte_count in r["languages_bytes"].items():
                aggregated_lang_bytes[lang] = aggregated_lang_bytes.get(lang, 0) + byte_count
        elif r["primary_language"] != "N/A":
            lang = r["primary_language"]
            aggregated_lang_bytes[lang] = aggregated_lang_bytes.get(lang, 0) + 1

    summary, active_model_label = generate_ai_summary(extracted_data, GEMINI_API_KEY)

    generate_local_svg_stats(
        len(extracted_data),
        total_stars,
        total_forks,
        aggregated_lang_bytes,
        active_model_label or "Cached Sync",
    )
    update_readme(summary)
    print("Execution complete. Native SVGs and dynamic README updated.")
