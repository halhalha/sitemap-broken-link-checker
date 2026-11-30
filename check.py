"""Broken link check for GitHub Actions, powered by the Apify Actor halhalha/url-health-check.

Reads its settings from environment variables (set by action.yml), runs the Actor through the Apify API,
writes a Markdown report to the job summary and sets outputs. Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ACTOR = os.environ.get("BLC_ACTOR", "halhalha~url-health-check")
API = os.environ.get("BLC_API", "https://api.apify.com/v2")
BROKEN = {"client_error", "server_error", "unreachable", "redirect_loop_or_limit"}


def lines(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    out = []
    for part in raw.replace(",", "\n").splitlines():
        part = part.strip()
        if part and not part.startswith("#"):
            out.append(part)
    return out


def flag(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    return default if not v else v in ("1", "true", "yes", "on")


def request(method: str, url: str, token: str, body: dict | None = None, timeout: int = 330):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        "User-Agent": "broken-link-check-action/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"null")
        except ValueError:
            payload = None
        return e.code, payload


def run_actor(token: str, actor_input: dict) -> list[dict]:
    """Start a run, wait for it, return the dataset items. Works for runs longer than the 5-minute sync limit."""
    code, res = request("POST", f"{API}/acts/{ACTOR}/runs", token, actor_input, timeout=60)
    if code >= 300:
        msg = ((res or {}).get("error") or {}).get("message") if isinstance(res, dict) else None
        raise SystemExit(f"Could not start the Apify Actor ({code}): {msg or res}. Check that APIFY token is valid.")
    run = res["data"]
    deadline = time.time() + int(os.environ.get("BLC_TIMEOUT", "1800"))
    while run.get("status") in ("READY", "RUNNING"):
        if time.time() > deadline:
            raise SystemExit(f"The check did not finish in time (run {run.get('id')}).")
        code, res = request("GET", f"{API}/actor-runs/{run['id']}?waitForFinish=60", token, timeout=90)
        if code < 300:
            run = res["data"]
    if run.get("status") != "SUCCEEDED":
        raise SystemExit(f"The check run ended as {run.get('status')}: {run.get('statusMessage') or ''}".strip())
    items, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"offset": offset, "limit": 1000, "clean": "true"})
        code, res = request("GET", f"{API}/datasets/{run['defaultDatasetId']}/items?{q}", token, timeout=90)
        if code >= 300 or not isinstance(res, list):
            raise SystemExit(f"Could not read the results ({code}).")
        items += res
        if len(res) < 1000:
            return items
        offset += 1000


def report(items: list[dict], max_rows: int = 50) -> tuple[str, list[dict]]:
    broken = [it for it in items if it.get("category") in BROKEN]
    redirected = [it for it in items if it.get("category") == "ok" and (it.get("redirects") or 0) > 0]
    md = ["## Broken link check", "",
          f"Checked **{len(items)}** URL(s): **{len(broken)} broken**, {len(redirected)} redirected, "
          f"{sum(1 for it in items if it.get('category') == 'ok')} ok.", ""]
    if broken:
        md += ["| Status | URL | Problem | Found in |", "|---|---|---|---|"]
        for it in broken[:max_rows]:
            md.append(f"| {it.get('statusCode') or '—'} | {it.get('url')} | {(it.get('error') or it.get('category') or '').replace('|', '/')} | {it.get('source') or ''} |")
        if len(broken) > max_rows:
            md.append(f"| … | {len(broken) - max_rows} more | | |")
    md += ["", "_Checked with [halhalha/url-health-check](https://apify.com/halhalha/url-health-check) on Apify._"]
    return "\n".join(md) + "\n", broken


def set_output(name: str, value) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    token = os.environ.get("BLC_TOKEN", "").strip()
    if not token:
        print("::error::apify-token is empty. Add your Apify API token as a repository secret (for example APIFY_TOKEN) and pass it as apify-token.")
        return 2
    urls, sitemaps = lines("BLC_URLS"), lines("BLC_SITEMAPS")
    if not urls and not sitemaps:
        print("::error::Give at least one URL in urls or one sitemap in sitemap-urls.")
        return 2
    actor_input = {"maxUrls": int(os.environ.get("BLC_MAX_URLS") or 500), "onlyProblems": False}
    if urls:
        actor_input["urls"] = urls
    if sitemaps:
        actor_input["sitemapUrls"] = sitemaps
    items = run_actor(token, actor_input)
    md, broken = report(items)
    out_path = os.environ.get("BLC_REPORT", "broken-link-report.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md)
    print(md)
    for it in broken[:50]:
        print(f"::warning title=Broken link::{it.get('statusCode') or ''} {it.get('url')} {it.get('error') or ''}".rstrip())
    set_output("checked", len(items))
    set_output("broken", len(broken))
    set_output("report", out_path)
    if broken and flag("BLC_FAIL", True):
        print(f"::error::{len(broken)} broken link(s) found.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
