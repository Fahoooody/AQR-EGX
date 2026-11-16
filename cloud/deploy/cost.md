# What the pilot costs (T-094)

Prices and allowances were read from Google's own pricing pages on **2026-11-16** and are quoted with their source.
They are not remembered values. The estimate is for **one execution per day** of a job with 1 vCPU, 2 GiB of memory
and a one-hour timeout, which is the configuration `deploy.sh` creates.

## The shape of the workload

| Quantity | Planning value | Why |
|---|---|---|
| Executions per month | 30 | one per evening |
| Duration per execution | 6 min steady state, 15 min worst case | whole-market snapshot (5 pages), 3 refresh names, two history batches of 10, documents, build |
| vCPU-seconds per month | 18,000 (at 10 min) | 30 × 600 s × 1 vCPU |
| GiB-seconds per month | 36,000 (at 10 min) | 30 × 600 s × 2 GiB |
| State written per month | ~300 MB | snapshot capture + raw pages + run logs + a 5–10 MB database backup per run |

## Against the current free allowances

| Line | Allowance | This pilot | Cost |
|---|---|---|---|
| **Compute (Cloud Run jobs)** | 342,857 vCPU-s and 642,857 GiB-s per month, at us-central1 rates ([Cloud Run pricing](https://cloud.google.com/run/pricing)) | 18,000 vCPU-s (5%), 36,000 GiB-s (6%) | **$0.00** |
| **Scheduler** | 3 jobs per billing account per month ([Cloud Scheduler pricing](https://cloud.google.com/scheduler/pricing)) | 1 job | **$0.00** |
| **Object storage** | 5 GiB-months standard, 5,000 Class A and 50,000 Class B operations per month ([Cloud Storage pricing](https://cloud.google.com/storage/pricing)) | ~0.3 GB/month growing; ~1,200 Class A writes/month | **$0.00** for about 16 months |
| **Image storage** | 0.5 GiB-months in Artifact Registry ([Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing)) | one image, ~250 MB | **$0.00** |
| **Logs** | 50 GiB per project per month (Cloud Logging) | a few MB per month | **$0.00** |
| **Network** | storage and job in the same region: no charge; responses from EGX/Yahoo are inbound | outbound is request headers only | **$0.00** |
| **Build** | 120 build-minutes per day | ~3 minutes per image build | **$0.00** |

**Expected bill: $0.00 per month**, provided the billing account's free allowances are not already consumed by
something else — they are per billing account, not per project, and they are shared.

## If the free allowances are not available

| Line | Rate | Monthly |
|---|---|---|
| vCPU | $0.000018 / vCPU-s | 18,000 × 0.000018 = **$0.32** |
| Memory | $0.000002 / GiB-s | 36,000 × 0.000002 = **$0.07** |
| Scheduler | $0.10 / job / month beyond 3 | **$0.10** |
| Storage | standard, single region, per GiB-month (region-specific; ~$0.02 in us-central1) | 0.3 GB → **$0.01** |
| **Total** | | **≈ $0.50 per month** |

## The one line that grows

Restoring the state downloads every object the job has published, because each execution starts with an empty disk.
The count grows with the evidence: about 10 new objects a day, so ~3,600 objects after a year. Class B reads are then
~109,000 per month against 50,000 free, which is **about $0.02 per month** at the published $0.0004 per 1,000. That is
the only cost that increases over time, and it increases slowly. It is also the reason the design uploads one object
per file instead of a tarball per day: a daily tarball would grow the bucket by ~300 MB a day and exhaust the 5 GiB
free allowance in about two weeks.

If the accumulated state ever needs to be bounded, the honest lever is retention of *snapshot* evidence with the
collector's own append-only rules respected — not deletion of captures. That is an owner decision, not a default.

## Caveats, stated rather than buried

* Cloud Run jobs are billed at the **instance-based rate with a one-minute minimum per instance**; a 20-second run still
  costs one minute. At this scale the minimum is irrelevant, but it is the reason a "run every 5 minutes" design would
  be a different conversation.
* Region tiers differ. `europe-west1` is a Tier 1 region; `me-central1` (Doha) is Tier 2 and would cost more per
  vCPU-second. The pilot uses `europe-west1`, which is also where the free-tier quantities are expressed.
* A paused scheduler job still counts as a job for billing.
* The 1 GiB outbound network free tier is North America only; this design has no meaningful outbound traffic.
* Cloud Run free-tier eligibility is not stated per region on the pricing page; the quantities are defined at
  us-central1 rates. If a region turns out not to be covered, the "if not available" table above applies — still
  under a dollar a month.
