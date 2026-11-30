# Third-party notices

Attribution only. Nothing here transfers ownership of upstream text, code or data,
and no upstream project endorses this work.

## Vendored inputs

| component | version | licence | in this artifact |
|---|---|---|---|
| SQLite amalgamation | 3.45.1 (2024-03-15) | public domain (SQLite dedication) | `vendor/sqlite-amalgamation-3450100.zip`; used only to provide `sqlite3ext.h` for the extension build |

## Python dependencies (hash-locked in `requirements.lock`)

| package | version | licence | role |
|---|---|---|---|
| pytest | 9.2.0 | MIT | test runner |
| zstandard | 0.25.0 | BSD-3-Clause | Zstandard bindings (the codec under test) |
| pluggy | 1.7.0 | MIT | pytest dependency |
| iniconfig | 2.3.1 | MIT | pytest dependency |
| packaging | 26.4 | Apache-2.0 / BSD-2-Clause | pytest dependency |
| Pygments | 2.21.0 | BSD-2-Clause | pytest dependency |

The extensions link only against the platform `libc`; `cdgfts.so` uses the public
SQLite extension API and resolves SQLite symbols through the loader, and
`cdgbp.so` is pure C with no external linkage.

## Corpora (cloned, never redistributed)

| cohort | upstream | licence / terms | redistributed here |
|---|---|---|---|
| CPython docs | `python/cpython` @ `60403a5` | PSF-2.0 | no |
| BIPs | `bitcoin/bips` @ `0d99ffd` | per-document declarations | no |
| Git docs | `git/git` @ `777489f` | GPL-2.0 | no |
| Kubernetes docs | `kubernetes/website` @ `cd5dc58` | CC-BY-4.0 docs, Apache-2.0 code | no |
| Django docs | `django/django` @ `c896b3e` | BSD-3-Clause | no |
| Flask docs | `pallets/flask` @ `49943b5` | BSD-3-Clause | no |
| NewsEdits AP (derived text) | NewsEdits release, see `DATA_ACQUISITION.md` | research release terms | **no** — derived from copyrighted news wire text; not redistributed |

**No copyrighted news text is redistributed in this repository or artifact.** The
AP cohort is identified by a pinned external artifact and a manifest digest; the
bytes stay upstream. Derived measurements do not create any right over the text.

## Prior work and notices already in the repository

* `third_party/uv-LICENSE-MIT.txt` (Astral uv README revisions).
* `third_party/PRISM-Edit-LICENSE.txt` (PRISM-Edit TimeConflict subset).
* WikECD (Verma, Setia, Demartini, *ACM Trans. Web* 20(3), 2026) is a published
  system compared against in R135. **Its package is not bundled here** and cannot
  be installed offline; the WikECD comparison is reported as not re-executed.
* TimIR (`repositum.tuwien.at`), MonetDB and Lucene are referenced in R140. Their
  components are not bundled; the image digest quoted in the manuscript
  (`sha256:a71e6e8c…`) identifies a third-party image that this artifact does not
  pull or verify.
* Git itself is used as a comparison engine via a system `git` binary; it is not
  bundled.
