# Performance Baseline

This file records reproducible response-time samples before a deployment so later measurements can be compared against the same server and operations. Measurements are end-to-end wall time and include client/network overhead; they are not isolated server CPU timings.

## Baseline: 2026-12-06

The live instance was still running version **3.3.0** and had not received the local changes being developed on this date. The user data and container were left untouched.

### Web server

Read-only `GET /LLMWikiNG/login` requests returned HTTP 200. One initial request completed in **228.6 ms**. Five immediately following requests measured:

| Samples | Minimum | Median | Mean | Maximum |
| --- | ---: | ---: | ---: | ---: |
| 5 warm requests | 16.1 ms | 24.3 ms | 24.6 ms | 34.6 ms |

The first request is kept separate because application caches may be cold. The observed 404 from a probe to `/LLMWikiNG/health` is not a valid health check and is excluded from this baseline.

Reproduce the login measurement from a machine with equivalent network access:

```sh
for i in 1 2 3 4 5; do
  curl --max-time 10 -sS -o /dev/null \
    -w "sample=$i code=%{http_code} total=%{time_total} starttransfer=%{time_starttransfer}\n" \
    http://<server>/LLMWikiNG/login
done
```

Record the first request separately from the next five. Do not follow redirects or submit credentials.

### MCP server

Each operation was called three times sequentially through the configured MCP connection. Values are wall-clock duration around the MCP tool call, rounded to milliseconds.

| MCP operation | Parameters | Samples | Median | Mean |
| --- | --- | --- | ---: | ---: |
| `okf_system_status` | no arguments | 44, 51, 40 ms | 44 ms | 45.0 ms |
| `okf_search` | `wiki=llmwiking-source`, query `authentication require_login login page` | 1,535, 1,559, 1,554 ms | 1,554 ms | 1,549.3 ms |
| `okf_matrix_search` | `wikis=llmwiking-source`, query `authentication login navigation`, `limit=5` | 1,411, 1,407, 1,448 ms | 1,411 ms | 1,422.0 ms |

To compare after an update, repeat the same operations with the same MCP client, arguments, server, and network path. Keep cold and warm runs separate, and record server version, number of repetitions, and whether searches used the same index contents. These samples are a baseline, not a performance guarantee or a controlled load test.
