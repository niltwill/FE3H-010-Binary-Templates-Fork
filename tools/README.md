# fe3h_containers.py

Extract / repack FE3H container files (Python 3, no extra packages).

| Type | Files | Notes |
|---|---|---|
| `block` | entry blocks: fixed_*.bin outer layer, VFX archives (5915...), UI stills (6157...), stage info, decal packages, 555, 3112 (StageGimmickMotion) | slots packed after the table |
| `kt` | `.river`, `.scen`, `.spkg` | 0x30 header, offset/size tables, 16-byte aligned slots |
| `mdlk` | MDLK0001 lists | G1M / G1CO entries back to back; each entry's size is at its +8; list padded to 16 |
| `pkg` | `.kldm` = stage packages 985+9m ... 992+9m | 9 sections, each an MDLK list |
| `ktgz` | `.gz` / `.bin.gz` and nested KtGz slots | `ktgz-d` / `ktgz-c` |

The monastery `.kldm` files (1318-1376) are one level deeper: an entry block with one slot,
which is a 1-section package holding the 9-section package.

```
python fe3h_containers.py tree 1324.kldm                 # show the nesting
python fe3h_containers.py extract -r 1324.kldm k_x       # unpack every level
python fe3h_containers.py repack k_x 1324_new.kldm
python fe3h_containers.py extract 993.river 993_x        # slot_000.bin, slot_001.g1t, manifest.json
python fe3h_containers.py extract -r 5946.bin fx_x       # VFX archive: slot_003.dec.g1t = decompressed textures
python fe3h_containers.py ktgz-d S060-Info.bin.gz S060-Info.bin
python fe3h_containers.py selftest -r *.river *.scen *.kldm   # extract + repack + byte compare
```

* The type is detected from the data; force it with `--type` if needed.
* Unchanged folders repack byte-identically. Changed slots may grow or shrink: offsets,
  sizes, the slot count and the file size field are rewritten with the alignment found in
  the original file (stored in manifest.json).
* `-r` unpacks nested containers into `<slot>.d/` folders and decompresses KtGz slots to
  `<slot>.dec.<ext>` (e.g. `slot_003.dec.g1t`). Edit the innermost files; `repack` on the top
  folder rebuilds every level. An unchanged `.dec` file keeps the original compressed bytes; a
  changed one is recompressed. A nested folder is only created when it repacks to the same
  bytes, so `-r` never changes an unedited file.
* KtGz: a size-table entry >= the block's length means the block is stored raw with no
  csize prefix (BinGz_DecompressKtGz 0x71004A4200). Re-compression uses zlib level 9 and
  stores a block raw whenever csize + 4 would reach the block's length, so the game never
  mistakes a zlib block for a raw one. Output won't match the original bytes exactly.
* Tested (byte-identical round trip, also with `-r`) on 1231 / 1324 `.kldm`, 692 / 754 `.scen`,
  993 `.river`, 10 `.spkg`, 2626 decal package, 8 VFX archives, 7 KtGz files and the entry
  blocks 2531, 2554, 2587, 5896, 5907, 5915, 6157. Editing tested on 1324 (resized G1M) and
  5946 (changed G1T recompressed).
