# What the pilot costs (T-094)

Prices and allowances were read from Google's own pages on **2026-11-16** and are quoted with their source. The estimate
is for **one manual execution per day** of a job with 1 vCPU, 2 GiB and a one-hour timeout, in **europe-west1 (Belgium,
Tier 1)**, with the state bucket in the **same region**.

This note replaces two earlier estimates. The first claimed $0.00 because of free allowances but used the wrong free
tier. The second over-corrected and claimed jobs get no compute allowance at all. The current Cloud Run free allowance
does apply to standard jobs, and Google's own Belgium example confirms it; the paid-compute case is still kept below
for a billing account that has already used its allowance.

| Earlier claim | Current reading |
|---|---|
| Cloud Run jobs are free because the request-based free tier applies | The **standard** free allowance is 342,857 vCPU-seconds and 642,857 GiB-seconds per month. Google's Belgium example uses 730 one-minute job executions (1 vCPU, 512 MiB) and prices them at **$0.00**. |
| Jobs get no free allowance because billing is instance-based | Instance-based billing explains the *one-minute minimum*, not an exclusion from the standard allowance. The paid rate is what applies **after** the allowance is used. |
| Object storage is free for about 16 months | The Cloud Storage free tier applies **only in `us-east1`, `us-west1` and `us-central1`**. A `europe-west1` bucket gets none of it. |
| Builds are free for 120 minutes a day | The current free tier is **2,500 build-minutes per month** on `e2-standard-2`. Still free at this scale. |

## Compute against the allowance

| Quantity | Planning value | Allowance used |
|---|---:|---:|
| Executions per month | 30 | — |
| Duration per execution | 10 min (600 s) | — |
| vCPU-seconds per month | 18,000 | **5.3%** of 342,857 |
| GiB-seconds per month | 36,000 | **5.6%** of 642,857 |

**Compute while the allowance remains: $0.00/month.** Google's published Belgium sanity check is a job in
`europe-west1` running 730 times a month for one minute at 1 vCPU and 512 MiB — 43,800 vCPU-seconds and 21,900
GiB-seconds per month — priced at **$0.00**, or **$0.45 without the free tier**. Our job is larger per execution but
uses about the same small fraction of the monthly allowance.

If the billing account has **used its allowance**, compute is not free. At the conservative published instance rate:

| Line | Rate | Quantity | Monthly |
|---|---|---:|---:|
| vCPU | $0.000024 / vCPU-s | 18,000 | $0.432 |
| Memory | $0.0000025 / GiB-s | 36,000 | $0.090 |
| **Paid compute, fallback** | | | **$0.522 ≈ $0.52** |

The pricing page also lists a lower instance rate ($0.0000126 / vCPU-s and $0.0000014 / GiB-s), which would make the
same workload about **$0.28**. The $0.52 figure is the deliberate conservative case.

## Everything else, including the bounded restore

The job now sets `AQR_RESTORE_PROFILE=bounded`. It restores the database, `manifest.json`, the mapping, document state,
run records, the 60 newest capture folders and the market index. The raw `raw/`, `archives/` and older capture objects
stay in the private bucket. That is a cutover requirement, not an optional tuning: it keeps the job's download below
256 MiB while the archive remains complete.

| Line | Rate | Quantity | Monthly |
|---|---|---:|---:|
| Cloud Build | $0.006 / build-minute on `e2-standard-2`, first 2,500 min/month free | ~6 min | **$0.00** |
| Image storage (Artifact Registry) | $0.10 / GB-month, first 0.5 GB free | ~0.3 GB, one image | **$0.00** |
| State storage, standard, `europe-west1` | ~$0.02 / GiB-month | 0.3 GiB, growing | **$0.006** |
| Class A operations | $0.05 / 10,000 | ~1,200 writes | **$0.006** |
| Class B operations | $0.004 / 10,000 | ~15,000 bounded reads (see below) | **$0.006** |
| Logs | $0.50 / GiB, first 50 GiB per project per month free | a few MB | **$0.00** |
| Network, bucket → job | same region is "the same location"; no transfer charge | ~0.1 GiB/month | **$0.00** |
| Network, source responses → job | inbound data transfer is free | a few hundred MB | **$0.00** |
| Network, job → internet | $0.12 / GiB; request headers only | kilobytes | **$0.00** |
| Cloud Scheduler | 3 jobs per billing account free, then $0.10/job/month | **none during the pilot** | **$0.00** |

**Planning figure with the allowance: about $0.02/month in the first month**, rising slowly as stored evidence grows.
**If the allowance has been used: about $0.54/month** ($0.52 compute + ~$0.02 storage/operations).

The one-minute minimum does not change this estimate: a 600-second run bills 600 seconds. It would matter for a design
that ran every few minutes, which this is not.

## What grows, and why the read line no longer does

A full restore used to read every object the bucket held, so Class B operations grew with history. The bounded profile
reads a fixed working set instead. Storage still grows because nothing in the bucket is deleted; the read count does
not.

| After | Objects stored | Stored | Storage/month | Reads/month | Non-compute/month |
|---|---:|---:|---:|---:|---:|
| 1 month | ~1,200 | 0.3 GiB | $0.006 | ~15,000 | **~$0.018** |
| 6 months | ~7,200 | 1.8 GiB | $0.036 | ~15,000 | **~$0.048** |
| 1 year | ~14,400 | 3.6 GiB | $0.072 | ~15,000 | **~$0.084** |

The reads are an estimate from the allowed prefixes and the 60-capture window, not a measured cloud count; the offline
verifier checks the profile and its byte bound, and the pilot record carries the actual `restore_downloaded_bytes`.
Deleting captures to save cents is not a default this work chooses. The raw archive stays in the bucket.

## What is not in this estimate

* **Egress from the cloud to the PC.** Pulling a snapshot with `python -m egxlab.ops.cloudjob pull` downloads a few
  hundred kilobytes a day; the first 1 GiB/month of internet egress is free and this is far below it.
* **A seeded bucket.** Copying the PC's existing 1.1 GiB collector state into the bucket would add ~1.4 GiB of storage
  (~$0.03/month) and one upload. That transfer has not been requested and has not been done.
* **Taxes and currency.** USD list prices, before VAT.

## Sources

* Cloud Run pricing — <https://cloud.google.com/run/pricing> (instance-based billing, one-minute minimum, Tier 1
  regions, the Belgium example and its $0.45 no-free-tier figure).
* Cloud Run free allowance — <https://cloud.google.com/free/docs/free-cloud-features> (342,857 vCPU-seconds and
  642,857 GiB-seconds per month).
* Cloud Build pricing — <https://cloud.google.com/build/pricing> and the same free-features page (2,500 minutes).
* Cloud Storage pricing — <https://cloud.google.com/storage/pricing> (operation prices, "data moves within the same
  location") and the free-tier table, which names `us-east1`, `us-west1` and `us-central1` only.
* Artifact Registry pricing — <https://cloud.google.com/artifact-registry/pricing>.
* Cloud Scheduler pricing — <https://cloud.google.com/scheduler/pricing>.
