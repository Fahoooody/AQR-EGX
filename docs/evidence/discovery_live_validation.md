# Discovery live validation (development container, 2026-10-05)

Environment: Claude Code cloud container; outbound HTTPS only through the session egress proxy (policy-enforced).
Transport: `egxlab.discovery.HttpTransport` (timeout 15 s / 6 s, per-host interval, descriptive User-Agent), origin `REAL`.
Results were stored in a temporary store (`/tmp/discovery_live_validation.sqlite`), not in the repository.
Blocked results below describe the egress policy of THIS container, not the availability of the sources on the owner's PC.

## 1. GitHub named-repo adapter (`github.repos`), unauthenticated, 5 requests (limit 6)

| Query | Request | Status | Result |
|---|---|---|---|
| `HKUDS/Vibe-Trading` | `GET https://api.github.com/repos/HKUDS/Vibe-Trading` | 403 | 0 leads; body `{"message":"GitHub access to this repository is not enabled for this session. Use add_repo to request access. ..."}` (egress policy, not GitHub) |
| `microsoft/qlib` | `GET https://api.github.com/repos/microsoft/qlib` | 403 | same policy message; 0 leads |
| `Fahoooody/AQR-EGX` (the session's own repository, substituted to exercise the live path) | `GET /repos/Fahoooody/AQR-EGX`, `GET /repos/Fahoooody/AQR-EGX/releases?per_page=5` | 200, 200 | 1 lead created (repo), state ADMITTED, lane `research_lead`, 0 release leads (no releases), 0 issuer claims |

A third request to `microsoft/qlib` was a diagnostic read of the 403 body. The two named repositories are therefore **pending local validation**
(they are not enabled for this session; `add_repo` was not called because attaching repositories is the owner's decision).

Observations recorded (origin `REAL`, parser `discovery/github/1`, one per fetch, including the 403s):

| URL | status | sha256 of raw bytes |
|---|---|---|
| /repos/HKUDS/Vibe-Trading | 403 | b3e03aaaff81d68730d67392a135ac3fdfdf022880c66632ab188d2fe084cda3 |
| /repos/microsoft/qlib | 403 | b3e03aaaff81d68730d67392a135ac3fdfdf022880c66632ab188d2fe084cda3 |
| /repos/Fahoooody/AQR-EGX | 200 | 9ac0ff16045c975ded12800ff57e747840b1b5377ce1a62ef1418d933c7dbfd1 |
| /repos/Fahoooody/AQR-EGX/releases?per_page=5 | 200 | 4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945 |

(Identical hashes for the two 403s are the identical policy message body.) Lead dedupe key: `github:fahoooody/aqr-egx`.

## 2. Blocked adapters: one live attempt each (`max_retries=0`, timeout 6 s)

| Adapter | Exact failure | Status |
|---|---|---|
| `openalex.api` | `FetchError: proxy_error: 403 Forbidden [https://api.openalex.org/works?search=momentum+emerging+markets&per-page=25&sort=publication_date%3Adesc]` | pending local validation |
| `arxiv.api` | `FetchError: proxy_error: 403 Forbidden [https://export.arxiv.org/api/query?search_query=all%3Amomentum+equity+markets&start=0&max_results=25&sortBy=submittedDate&sortOrder=descending]` | pending local validation |
| `semanticscholar.api` | `FetchError: proxy_error: 403 Forbidden [https://api.semanticscholar.org/graph/v1/paper/search?query=momentum+premium&limit=25&fields=title%2Cyear%2CexternalIds%2Curl%2CpublicationDate%2Cvenue]` | pending local validation |
| `gdelt.api` | `FetchError: proxy_error: 403 Forbidden [https://api.gdeltproject.org/api/v2/doc/doc?query=Egypt+stock+exchange&mode=artlist&format=json&maxrecords=25&sort=datedesc]` | pending local validation |
| `rss.publisher` (feed `https://feeds.bbci.co.uk/news/business/rss.xml`, chosen only as a probe) | `FetchError: proxy_error: 403 Forbidden [https://feeds.bbci.co.uk/news/business/rss.xml]` | pending local validation |
| `egx.disclosures` (DISABLED; probed by direct call, the runner refuses it live) | `RobotsDisallowed: robots_unavailable: ProxyError: 403 Forbidden [https://www.egx.com.eg/en/disclosures]` (robots.txt unreachable, treated as disallow) | pending local validation; layout unverified |

The proxy denial surfaces as a CONNECT 403 (`httpx.ProxyError`). `HttpTransport` does not retry it inside one call; the queue marks the lead FAILED/retriable.
Parsers for all six are tested only against hand-made fixtures in `fixtures/http/`, so real-format drift is not yet ruled out.
