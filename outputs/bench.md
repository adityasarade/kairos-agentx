# Kairos offline benchmark

Measured 2026-12-08 UTC on Darwin 27.2.0 arm64 with 10 logical CPUs and Python 3.15.0. Reproduce with `python3 tools/bench.py`.

## Agent latency and throughput

Per-word latency times `Agent.observe`, including any counted search triggered by that word. The catalogue and gate are warm. Throughput includes start, all words and finish. Both throughput runs process the same ordered corpus 3 times with one agent per worker and a shared ambiguity model and gate.

| Dataset | Requests | Words | p50 / p95 / p99 (ms) |
|---|---:|---:|---:|
| dev | 300 | 3,987 | 0.032 / 0.223 / 0.517 |
| synth_A | 600 | 8,002 | 0.026 / 0.203 / 0.235 |
| synth_B | 600 | 8,189 | 0.031 / 0.088 / 0.238 |
| synth_C | 600 | 10,779 | 0.037 / 0.095 / 0.253 |
| synth_D | 300 | 6,654 | 0.048 / 0.118 / 0.272 |
| synth_E | 400 | 7,181 | 0.041 / 0.104 / 0.260 |
| synth_mixed | 300 | 4,049 | 0.030 / 0.173 / 0.248 |
| **All** | **3,100** | **48,841** | **0.034 / 0.124 / 0.255** |

- **Single worker (one CPU-bound thread, no CPU pinning)** — 17,867 words/s.
- **4 threads** — 18,814 words/s.
- **Benchmark process peak RSS** — 43.3 MiB with datasets, agents and samples in memory. Scale workers are separate processes.
- **Standalone agent peak RSS** — 33.7 MiB median across the five cold runs.
- **Cold start** — median 134.5 ms across five fresh processes (99.1, 112.9, 146.7, 184.3, 134.5 ms). Timing includes interpreter startup, imports, model and gate setup, search-index warmup and one three-word request. The filesystem cache was warm.

## Catalogue scale

Each size runs in a fresh process. Seed 19 cycles through the kit catalogue, resamples colours and brands within each category, preserves sizes, and jitters prices by up to ₹250. Build time includes generating attributes in memory. RSS is the process high-water mark at build end. RSS increase is the change from the high-water mark after imports and loading the original catalogue.

Each query mix contains 100 category hits, 100 hits with all five filters, 100 misses at an impossible price and 100 misses on an absent category. Queries are shuffled. Timing covers the ambiguity count only.

| Rows | Build (s) | Peak RSS (MiB) | RSS increase (MiB) | Query p50 / p95 / p99 (ms) | Price miss p95 (ms) |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.014 | 34.4 | 3.2 | 0.0005 / 0.0019 / 0.0026 | 0.0002 |
| 100,000 | 0.119 | 49.1 | 17.7 | 0.0004 / 0.0028 / 0.0047 | 0.0002 |
| 1,000,000 | 1.267 | 194.2 | 162.9 | 0.0005 / 0.0086 / 0.0266 | 0.0003 |

The model indexes category, colour, size and brand in 4,096-row bitset blocks in price order. A binary search locates the price prefix, and the count intersects posting blocks until it reaches ten matches or exhausts the prefix. The scale measurements cover ambiguity counts. Product retrieval through the kit's separate counted search is outside this scale test.

### Flat-scan baseline

These figures come from the checked-in benchmark before indexing. Across all 48,841 words, per-word p50 / p95 / p99 was 0.042 / 0.135 / 0.266 ms. Single-worker and four-thread throughput were 15,725 and 16,433 words/s. Median standalone peak RSS was 32.9 MiB and median cold start was 90.4 ms.

| Rows | Build (s) | Peak RSS (MiB) | RSS increase (MiB) | Query p50 / p95 / p99 (ms) | Price miss p95 (ms) |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.007 | 32.2 | 1.4 | 0.076 / 0.100 / 0.108 | 0.104 |
| 100,000 | 0.063 | 43.3 | 12.6 | 0.746 / 1.052 / 1.330 | 1.319 |
| 1,000,000 | 0.616 | 156.3 | 125.8 | 4.894 / 10.039 / 10.586 | 10.512 |

### Posting representation comparison

Each cell is the median across three fresh-process runs of the same 400-query mix. Both variants use the same price ordering and price bound. The sorted-array prototype stores unsigned row ranks in `array('I')`, bisects the shortest posting at the price cutoff, and checks those ranks in the other postings by binary search.

| Rows | Bitset p50 / p95 (ms) | Sorted-array p50 / p95 (ms) | Bitset peak RSS (MiB) | Sorted-array peak RSS (MiB) |
|---:|---:|---:|---:|---:|
| 10,000 | 0.0004 / 0.0018 | 0.0004 / 0.0577 | 34.1 | 33.0 |
| 100,000 | 0.0005 / 0.0028 | 0.0004 / 0.2317 | 48.4 | 47.8 |
| 1,000,000 | 0.0005 / 0.0077 | 0.0009 / 1.4884 | 193.4 | 203.6 |

The implementation uses bitsets for their lower mixed-query p95 at every measured size and lower peak RSS at one million rows. Sparse combinations can still visit every populated block in the smallest posting. At one million rows, the indexed build took 1.267 s and 194.2 MiB peak RSS, compared with 0.616 s and 156.3 MiB for the flat scan.

## Compute cost model

Assume a 2-vCPU VM at a hypothetical on-demand rate of **$0.025/hour**, and provision for 50% of measured single-worker throughput (8,934 words/s) as a planning allowance for deployment overhead. The host and discount are assumptions, and HTTP throughput and VM performance were outside this run.

For an LLM called once per word, assume 200 input tokens per call (instructions, schema and rolling prefix) at $0.15/M and 30 output tokens at $0.60/M. Prices are illustrative. The measured corpus averaged 15.76 words per shopping request.

| Volume | Kairos VM compute | LLM per word |
|---|---:|---:|
| 1M streamed words | $0.0008 | $48.00 |
| 1M complete shopping requests | $0.0122 | $756.25 |

Kairos formula: words ÷ provisioned words/s ÷ 3,600 × hourly rate. LLM formula: words × token cost per call. The estimates cover active compute or token charges. A VM running 730 hours/month costs $18.25/month at the stated rate. Both estimates exclude external search, storage, load balancers, network and taxes.
