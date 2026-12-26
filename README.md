# bloody-sorter

External merge sort for 24-byte keys and byte payloads, written in Blood 0.0.23 with no C. Records are buffered in memory; when the buffer fills, sorted runs are written to a folder, and a final merge returns the records in key order. The repository's `example/` package runs the example below; `tools/check.sh` checks and tests the library, builds the example, runs it, and compares its output with `example/expected.txt`.

## Take it from GitHub

```text
blood pkg add https://github.com/cajasmota/bloody-sorter.git --name=bloody_sorter --rev=COMMIT --caps Fs
```

## Key rules

Each record is a 24-byte key plus a payload of raw bytes. Keys are compared as unsigned bytes from first to last.

- The first `identity` bytes are the record identity. `identity` is the last argument of `Sorter.new` and defaults to 16. Among all records with the same first `identity` bytes, `Sorter.merge` delivers only the first one in key order and counts the rest as duplicates dropped.
- `identity` 0 keeps every record: nothing is a duplicate. `identity` 24 makes only identical keys duplicates. Values above 24 act as 24.
- The bytes after the identity decide which record with the same identity wins. With the default of 16, put an arrival number in bytes 16..24, big-endian, so the smallest number — the first record written — has the smallest key and wins. If the whole key matches, only one of the identical keys is delivered.
- The payload is not part of the key and can be any bytes.

## What it can and cannot do

It can:

- Sort records through a bounded buffer, spilling sorted `<tag>.run0`, `<tag>.run1`, ... files into a folder and streaming each run in chunks during one final merge.
- Sort entirely in memory when nothing spills; in that case it writes no files and does not need the folder to exist.
- Deduplicate by the first `identity` key bytes (16 by default, 0 keeps all) while merging, passing each kept full key and payload to a callback and returning the number of duplicates dropped. In memory and after spilling, the same records are kept.
- Merge many runs with a binary heap of run heads, so each record costs about log2(runs) key comparisons rather than one per run. Ties between equal keys go to the lower run number, so the earlier run's record wins.
- Preallocate with `Sorter.expect` up to the configured limits, capped so a buffer reservation never exceeds the offset limit.
- Spill before a buffered record's offset plus payload length could pass the 32-bit run format's limit, and refuse a single payload longer than that limit with a failure message naming bloody-sorter, the payload length and the limit.

It cannot:

- Run in parallel. The implementation is single-threaded and has no locking: do not use the same folder and tag from two sorters at once.
- Merge in several passes. The final merge reads all runs at once and keeps a read buffer for every run, so memory grows with the number of runs.
- Store a single payload longer than 4,294,967,271 bytes (`4294967295 - 24`). Buffered offsets and payload lengths are stored as `u32`, and a run record stores `24 + payload length` in a `u32`, so a record's offset plus payload length may not exceed that limit. `max_bytes` can be larger, but `Sorter.add` spills before the limit would be passed; a single payload over the limit stops with a message naming bloody-sorter, the payload length and the limit.
- Create the run folder. The folder given to `Sorter.new` must already exist; it is not created when a spill needs it.
- Take over an existing tag safely. Run file names start at `.run0` for every sorter: each spill truncates and overwrites the file at its current number, while existing files of the same tag at numbers the sorter never reaches are neither read nor deleted. Do not mix a sorter with unrelated files in its tag's namespace.
- Recover after a crash. Run files are written directly (not atomically), so a crash can leave partial or completed `<tag>.runN` files behind. `Sorter.merge` attempts to delete the run files it recorded on normal completion or an ordinary error (including a failing callback), but a crash leaves them, and a later sorter with the same tag overwrites from `.run0` as it spills again and leaves any stale higher-number runs in place.
- Enforce the limits strictly: `max_bytes` counts buffered payload bytes only, not keys or record metadata, and `max_recs` counts records. One record is always accepted before the first spill, and a single payload larger than `max_bytes` is still kept whole if it fits the offset limit. The offset limit always applies, even when `max_bytes` is larger.

## Speed

`bench/` sorts 1,000,000 records (24-byte keys, 16-byte payloads) into about 4, 64 and 512 runs and times
the merge only; `tools/check.sh` does not run it. On one Apple Silicon Mac, three runs:

| Runs | heap of run heads | linear scan used before |
|---:|---:|---:|
| 4 | 56 ms | 54 ms |
| 64 | 87 ms | 312 ms |
| 512 | 146 ms | 2,340 ms |

## Example

From an empty folder:

```sh
git clone https://github.com/cajasmota/bloody-sorter
```

Create `workspace.blood`:

```blood
Workspace {
    members: [".", "bloody-sorter"]
    toolchain: "0.0.23"
}
```

Create `package.blood`:

```blood
Package {
    name: "bloody-sorter-example"
    entry: "bloody_sorter.example.main"
    deps: [Dep { name: "bloody_sorter", source: .Path { path: "bloody-sorter" } }]
}
```

Create `main.blood`:

```blood
namespace bloody_sorter.example

/// Builds a 24-byte key from a 16-byte identity and a big-endian arrival number.
priv fn key_of(id: str, arrival: u64) -> [u8; 24] {
    let bytes = std.bytes.of_str(id)
    let key = [0u8; 24]
    for i in 0..16 { key[i] = bytes[i] }
    for i in 0..8 {
        key[16 + i] = ((arrival >> (56 - 8 * i)) & 255).to_u8()
    }
    key
}

/// Feeds five records in arrival order, keeping the sorter usable if an add fails.
priv fn add_records(mut s: bloody_sorter.Sorter) needs { std.sys.Fs } fails { std.sys.IoError } {
    s.add(key_of("account-00000001", 0), std.bytes.of_str("first writer"))?
    s.add(key_of("account-00000003", 1), std.bytes.of_str("charlie"))?
    s.add(key_of("account-00000002", 2), std.bytes.of_str("bravo"))?
    s.add(key_of("account-00000001", 3), std.bytes.of_str("second writer"))?
    s.add(key_of("account-00000004", 4), std.bytes.of_str("delta"))?
}

/// Sorts five records through a 32-byte buffer, with a duplicate across two runs.
pub fn main() fails { std.sys.IoError } {
    provide { std.sys.Host } {
        let tmp = std.test.TempDir.with_prefix("bloody-sorter-example")?
        defer std.test.TempDir.close(move tmp)?
        let dir = std.test.TempDir.path(tmp)
        let s = bloody_sorter.Sorter.new(dir, "example", 32, 100)
        let fed = try add_records(mut s)
        let dropped = bloody_sorter.Sorter.merge<std.sys.IoError>(s, { _key, payload =>
            std.sys.Stdio.write_out(payload)?
            std.sys.Stdio.write_out(b"\n")?
        })?
        fed?
        let line = "duplicates dropped: $dropped\n"
        std.sys.Stdio.write_out(std.bytes.of_str(line))?
    }
}
```

```sh
blood build bloody_sorter.example.main -o example-bin
./example-bin
```

Output:

```text
first writer
bravo
charlie
delta
duplicates dropped: 1
```
