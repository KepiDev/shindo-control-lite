# Fast-sync validation

This version adds active local snapshot caching, a conditional HTTP response, explicit estimates, and immutable error resolutions. A synthetic benchmark of the local-update path measured a median before/after of 8.785 / 1.475 seconds; this is a fixture measurement, not an external provider latency guarantee. A separate local two-hour stability observation of the matching feature set recorded 121 samples over 7236.3 seconds, maximum gap 60.658 seconds, zero observed HTTP errors, expected 200/304 responses and an unchanged process. It is an aggregate, not a distributed load test or a claim that every installation is stable. Public checkout tests are independently executed; no production receipts, process IDs, paths, or private logs included.

Run `python -B -m unittest discover -v` and `node --check shell.js` (Node only for the syntax check).
