# bloody-sorter

External merge sort for fixed 24-byte keys and byte payloads, written in Blood 0.0.23 with no C. Records are buffered in memory; when the buffer fills, sorted runs are written to a folder, and a final merge returns the records in key order. The repository's `example/` package runs the example below; `tools/check.sh` checks and tests the library, builds the example, runs it, and compares its output with `example/expected.txt`.

## Key rules

Each record is a 24-byte key plus a payload of raw bytes. Keys are compared as unsigned bytes from first to last.

- Bytes 0..16 are the record identity. Among all records with the same first 16 bytes, `Sorter.merge` delivers only the first one in key order and counts the rest as duplicates dropped.
- Bytes 16..24 decide which record with the same identity wins. Put an arrival number there, big-endian, so the smallest number — the first record written — has the smallest key and wins. If the last 8 bytes also match, only one of the identical keys is delivered.
- The payload is not part of the key and can be any bytes.

## What it can and cannot do

It can:

- Sort records through a bounded buffer, spilling sorted `<tag>.run0`, `<tag>.run1`, ... files into a folder and streaming each run in chunks during one final merge.
- Sort entirely in memory when nothing spills; in that case it writes no files and does not need the folder to exist.
- Deduplicate by the first 16 key bytes while merging, passing each kept full key and payload to a callback and returning the number of duplicates dropped.
- Preallocate with `Sorter.expect` up to the configured limits, and reject cut-short or corrupt run files instead of treating them as a normal end of data.

It cannot:

- Run in parallel. The implementation is single-threaded and has no locking: do not use the same folder and tag from two sorters at once.
- Merge cheaply with many runs. The final merge scans every run for every record (including records later dropped), so work grows with records times runs, and it keeps a read buffer for every run. There is no multi-pass merge and no heap of run heads.
- Exceed 32-bit buffer offsets or payload lengths safely. Offsets and payload lengths are stored as `u32`, and `max_bytes` is not capped to 32 bits. If a buffer reaches or passes 4 GiB, offsets wrap modulo 2^32; a payload of 4 GiB or more has its length wrapped the same way by the non-trapping conversion. A run record also adds 24 bytes to its payload length in a `u32`, so keep `max_bytes` and payloads safely below 4 GiB. Values above the limit can silently write the wrong payload bytes or trap.
- Create the run folder. The folder given to `Sorter.new` must already exist; it is not created when a spill needs it.
- Take over an existing tag safely. Run file names start at `.run0` for every sorter: each spill truncates and overwrites the file at its current number, while existing files of the same tag at numbers the sorter never reaches are neither read nor deleted. Do not mix a sorter with unrelated files in its tag's namespace.
- Recover after a crash. Run files are written directly (not atomically), so a crash can leave partial or completed `<tag>.runN` files behind. `Sorter.merge` attempts to delete the run files it recorded on normal completion or an ordinary error (including a failing callback), but a crash leaves them, and a later sorter with the same tag overwrites from `.run0` as it spills again and leaves any stale higher-number runs in place.
- Enforce the limits strictly: `max_bytes` counts buffered payload bytes only, not keys or record metadata, and `max_recs` counts records. One record is always accepted before the first spill, and a single payload larger than `max_bytes` is still kept whole.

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
    entry: "bloody.sorter.example.main"
    deps: [Dep { name: "bloody_sorter", source: .Path { path: "bloody-sorter" } }]
}
```

Create `main.blood`:

```blood
namespace bloody.sorter.example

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
priv fn add_records(mut s: bloody.sorter.Sorter) needs { std.sys.Fs } fails { std.sys.IoError } {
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
        let s = bloody.sorter.Sorter.new(dir, "example", 32, 100)
        let fed = try add_records(mut s)
        let dropped = bloody.sorter.Sorter.merge<std.sys.IoError>(s, { _key, payload =>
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
blood build bloody.sorter.example.main -o example-bin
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
