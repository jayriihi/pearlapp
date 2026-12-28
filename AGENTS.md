# Live Trace local development

Use the existing `pearl311` interpreter and run the preview from the repository root.
Always bind to **0.0.0.0:5011**. The Mac has an eero reservation for **192.168.4.60**.

```sh
/Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -B tools/run_live_trace_local.py \
  --key-file /Users/jayriihiluoma/.config/upwind-sports/wg_api_key --host 0.0.0.0 --port 5011
```

- Mac: http://127.0.0.1:5011/live-trace/1
- iPhone on the same Wi-Fi: http://192.168.4.60:5011/live-trace/1
- Bermuda Tides: use `/live-trace/tides` on both addresses.

Before starting, inspect the listener with `lsof -nP -iTCP:5011 -sTCP:LISTEN`.
Check its PID, command and working directory. Stop only confirmed obsolete Live Trace
previews. If another service owns the port, investigate and report the conflict.
Never silently select another port. Verify both pages on both addresses after restart,
including the forecast status and populated tide predictions.

Keep the key private and preserve both caches under `instance/live-trace-windguru`
and `instance/live-trace-tides`. Preserve existing work and production settings.
The launcher can load Astronomy Engine from the ignored `.live-trace-deps` directory.
If missing from both there and pearl311, install only that package locally:

```sh
/Users/jayriihiluoma/miniconda3/envs/pearl311/bin/python -m pip install --no-deps --target .live-trace-deps astronomy-engine==2.1.19
```
