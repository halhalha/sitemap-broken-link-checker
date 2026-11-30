# Sitemap Broken Link Checker (GitHub Action)

Check every page in your **sitemap** (or any list of links) for broken links on each push or on a schedule.
The job fails when a link returns **4xx/5xx**, times out, or loops in redirects, and the job summary lists each broken URL with its status code and where it was found.

- Follows sitemap indexes and `.xml.gz` sitemaps
- Full redirect chains and response times in the JSON report
- Respects `robots.txt`; private and invalid addresses are skipped
- Runs on [Apify](https://apify.com) with the Actor [`halhalha/url-health-check`](https://apify.com/halhalha/url-health-check), so your runner does not make thousands of requests itself

## Usage

```yaml
name: Broken links
on:
  schedule:
    - cron: "0 3 * * 1"      # every Monday
  workflow_dispatch:

jobs:
  links:
    runs-on: ubuntu-latest
    steps:
      - uses: halhalha/sitemap-broken-link-checker@v1
        with:
          apify-token: ${{ secrets.APIFY_TOKEN }}
          sitemap-urls: https://example.com/sitemap.xml
          max-urls: 1000
```

Check a fixed list of links instead (for example after a docs deploy):

```yaml
      - uses: halhalha/sitemap-broken-link-checker@v1
        with:
          apify-token: ${{ secrets.APIFY_TOKEN }}
          urls: |
            https://example.com/
            https://example.com/pricing
            https://example.com/docs/getting-started
          fail-on-broken: "false"
```

## Inputs

| Input | Required | Default | What it does |
|---|---|---|---|
| `apify-token` | yes | | Your Apify API token. Add it as a repository secret. |
| `urls` | no | | Links to check, one per line or comma separated |
| `sitemap-urls` | no | | Sitemap or sitemap index links; every listed page is checked |
| `max-urls` | no | `500` | Most URLs per run (up to 5000) |
| `fail-on-broken` | no | `true` | Fail the job when a link is broken |
| `report-path` | no | `broken-link-report.json` | Where to write the full JSON report |

Give `urls`, `sitemap-urls`, or both.

## Outputs

`checked` (URLs checked), `broken` (broken URLs), `report` (path of the JSON report). Upload the report with `actions/upload-artifact` if you want to keep it.

## Cost

The check runs on your Apify account and costs **$0.0005 per URL checked** ($0.50 per 1,000 URLs); invalid, private and robots-blocked URLs are free. Apify's free plan includes monthly platform credit, enough for a few thousand checks. Create a token at [Apify Console → Settings → Integrations](https://console.apify.com/settings/integrations).

## What counts as broken

| Category | Meaning |
|---|---|
| `client_error` | 4xx answer (404, 410, 403 …) |
| `server_error` | 5xx answer |
| `unreachable` | DNS failure, TLS error, timeout, connection refused |
| `redirect_loop_or_limit` | more than 10 redirects |

Redirected links that end in a 2xx answer are counted separately and do not fail the job.

## Also usable without GitHub

The same check runs from the Apify API, Python, n8n, Make, Zapier or an AI agent (MCP: `https://mcp.apify.com?tools=halhalha/url-health-check`). See the [Actor page](https://apify.com/halhalha/url-health-check).

## License

MIT
