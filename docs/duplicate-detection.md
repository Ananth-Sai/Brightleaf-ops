# Duplicate Detection & Idempotency Design (Module 1 Deliverable)

## Why Multi-Layer Idempotency Is Required
Per the In-Store Hub File Exchange Specification (Section 1 & Section 2):
1. Integrated software **must never delete, move, rename, or lock files in `outbox/`** because other programs (payroll export, accounting tool) read the same folder.
2. After a network or power outage, the hub writes delayed batches when it recovers and **may write the same batch more than once** (under a new filename such as `TLOG_BL02_000052-1.xml` vs `TLOG_BL02_000052.xml`) or **write a batch whose transactions partially overlap an earlier batch** (such as `TLOG_BL01_000033.xml`, which repeats 4 transactions from an earlier batch alongside 23 new transactions).

## Three-Tier Duplicate Prevention Strategy

### 1. Exact File + Content Hash Skip (`(filename, file_hash)`)
- Every time the background watcher scans `outbox/`, it computes the SHA-256 hash of each file's UTF-8 payload and checks `import_logs` for `(filename, file_hash)`.
- If that exact file has already been processed, it is skipped in $O(1)$ without re-parsing.

### 2. Content-Addressed Duplicate File Detection (`file_hash`)
- If a file arrives under a different filename (e.g., `TLOG_BL02_000052.xml` arriving after `TLOG_BL02_000052-1.xml`, or a re-emitted `DUP_TLOG_BL01_000001.xml`), its SHA-256 content hash matches an already-`ACCEPTED` batch in `import_logs`.
- The connector records an audit entry in `import_logs` with `status="DUPLICATE"` and `duplicates_skipped` equal to the batch size, creating zero duplicate rows.

### 3. Transaction-Level Natural Key (`UNIQUE(store_id, seq)`)
- Because a recovered hub can emit an overlapping batch file (different SHA-256 hash, different `batchSeq`, but containing a subset of transactions already sent in a prior batch), file-level hashing alone is insufficient.
- Every transaction carries a store-scoped monotonic sequence number `seq`. We enforce a database constraint `UniqueConstraint("store_id", "seq")` on `transactions` and check `(store_id, seq)` before inserting each transaction.
- When `TLOG_BL01_000033.xml` (27 total transactions) is processed, the 4 overlapping transactions are skipped and counted in `import_logs.duplicates_skipped = 4`, while the 23 new transactions are committed (`records_accepted = 23`).

### 4. Outbound Change-File Idempotency (`changeId`)
- Outbound price-change batches use a primary key `change_id` (`CHG-YYYYMMDD-NNNN`) in `price_change_batches` and are written atomically as `<changeId>.xml.tmp` before renaming to `<changeId>.xml`.
- Even if the platform or simulator restarts, the same `changeId` is never applied twice (returning `result="ALREADY_APPLIED"`).
