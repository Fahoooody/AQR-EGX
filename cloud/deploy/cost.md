# What the pilot costs (T-094)

Prices and allowances were read from Google's own pages on **2026-11-16** and are quoted with their source. They are not
remembered values. The estimate is for **one manual execution per day** of a job with 1 vCPU, 2 GiB and a one-hour
timeout, in **europe-west1 (Belgium, a Tier 1 region)**, with the state bucket in the **same region**.

This document replaces an earlier estimate that claimed $0.00 because of free allowances. That claim was wrong in three
places, and they are corrected below rather than quietly dropped:

| The earlier claim | What the pages actually say |
|---|---|
| Cloud Run jobs fit inside the free tier | The free tier is published under "Limits for **request-based billing**". Jobs are billed at the **instance-based** rate, for the instance's whole lifetime with a **one-minute minimum**. No page states that jobs consume that allowance, so this estimate assumes they do not. |
| Object storage is free for about 16 months | The Cloud Storage free tier applies **only in `us-east1`, `us-west1` and `us-central1`**. A bucket in `europe-west1` gets none of it. |
| Builds are free for 120 minutes a day | The current free tier is **2,500 build-minutes per month** on `e2-standard-2`. Still free at this scale, but the number was wrong. |

## The shape of the workload

| Quantity | Planning value | Why |
|---|---|---|
| Executions per month | 30 | one per evening |
| Duration per execution | 10 min (600 s) | whole-market snapshot, 3 refresh names, two history batches of 10, documents, market build |
| vCPU-seconds per month | 18,000 | 30 × 600 s × 1 vCPU |
| GiB-seconds per month | 36,000 | 30 × 600 s × 2 GiB |
| Objects written per run | ~40 | capture files, raw pages, run record and step logs, one database copy |
| State stored after one month | ~0.3 GiB | snapshots and captures dominate; the database copy is 5–10 MiB |
| Builds per month | 2 | a deploy and a repair |

The one-minute minimum is irrelevant here — a 600-second run bills 600 seconds. It would matter for a design that ran
every five minutes, which this is not.

## Itemised, at published rates

| Line | Rate | Quantity | Monthly |
|---|---|---|---|
| Cloud Run job, vCPU | $0.000024 / vCPU-s | 18,000 | **$0.432** |
| Cloud Run job, memory | $0.0000025 / GiB-s | 36,000 | **$0.090** |
| Cloud Build | $0.006 / build-minute on `e2-standard-2`, first 2,500 minutes/month free | ~6 min | **$0.00** |
| Image storage (Artifact Registry) | $0.10 / GB-month, first 0.5 GB free | ~0.3 GB, one image | **$0.00** |
| State storage (Cloud Storage, standard, europe-west1) | ~$0.02 / GiB-month | 0.3 GiB, growing | **$0.006** |
| Class A operations | $0.05 / 10,000 | ~1,200 writes | **$0.006** |
| Class B operations | $0.004 / 10,000 | ~36,000 reads (see below) | **$0.014** |
| Logs | $0.50 / GiB, first 50 GiB per project per month free | a few MB | **$0.00** |
| Network, bucket → job | same region is "the same location"; no data transfer charge | 0.3 GiB/month | **$0.00** |
| Network, source responses → job | inbound data transfer is free | a few hundred MB | **$0.00** |
| Network, job → internet | $0.12 / GiB; the job sends request headers only | kilobytes | **$0.00** |
| Cloud Scheduler | 3 jobs per billing account free, then $0.10/job/month | **none during the pilot** | **$0.00** |

**Planning figure: about $0.55 per month** in the first month, and **about $0.77 after a year** once restoring the
accumulated evidence is counted (the table below shows why).

The pricing page also lists a lower instance-based rate table ($0.0000126 per vCPU-second and $0.0000014 per GiB-second).
If that is the rate the billing account is charged, compute falls to **$0.28** and the first month to **$0.31**. The
estimate above deliberately uses the higher number: the point of an estimate is to not be surprised.

## What grows, and why it is the reads rather than the storage

Each execution starts with an empty disk and restores the state before opening it, so every run reads every object the
bucket holds. That makes Class B reads — not storage — the line that grows:

| After | Objects stored | Stored | Storage/month | Reads/month | Total/month |
|---|---|---|---|---|---|
| 1 month | ~1,200 | 0.3 GiB | $0.006 | ~36,000 | **$0.55** |
| 6 months | ~7,200 | 1.8 GiB | $0.036 | ~216,000 | **$0.65** |
| 1 year | ~14,400 | 3.6 GiB | $0.072 | ~432,000 | **$0.77** |

So the growth is about **two cents a month for every month of history**, and by the end of a year the restore is the
largest line after compute. That is a design consequence, not a pricing surprise, and it is worth stating plainly: a
design that restores only the database and the market pointers would remove almost all of it, at the cost of a capture
history that the collector would then rebuild under its own caps.

Bounding the bucket is an owner decision, and the honest lever is retention of *snapshot* evidence with the collector's
append-only rules respected. Deleting captures to save pennies is not a default this work chooses.

## What is not in this estimate

* **Egress from the cloud to the PC.** Pulling a snapshot with `python -m egxlab.ops.cloudjob pull` downloads a few
  hundred kilobytes a day; the first 1 GiB/month of internet egress is free and this is far below it. It is listed so
  that the number is not missing rather than because it costs anything.
* **A seeded bucket.** Copying the PC's existing 1.1 GiB collector state into the bucket would add ~1.4 GiB of storage
  (~$0.03/month) and one upload. That transfer has not been requested and has not been done.
* **Taxes and currency.** USD list prices, before VAT.

## Sources

* Cloud Run pricing — <https://cloud.google.com/run/pricing> (rates, the instance-based billing statement and its
  one-minute minimum, the Tier 1 / Tier 2 region lists).
* Cloud Build pricing — <https://cloud.google.com/build/pricing> and the free-tier table on
  <https://cloud.google.com/free/docs/free-cloud-features>.
* Cloud Storage pricing — <https://cloud.google.com/storage/pricing> (operation prices, the "data moves within the same
  location" rule) and the free-tier table, which names `us-east1`, `us-west1`, `us-central1` only.
* Artifact Registry pricing — <https://cloud.google.com/artifact-registry/pricing>.
* Cloud Scheduler pricing — <https://cloud.google.com/scheduler/pricing>.
