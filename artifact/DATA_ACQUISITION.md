# Data acquisition

No corpus bytes are redistributed. Every cohort is a public Git history (six) or a
pinned external release (one), identified by commit and by the manifest digest the
harness asserts before it measures anything. The frozen digests are in
`validation/cohort_manifest.json`; a mismatch there invalidates the run, it is not
worked around.

## Reproduction commands

Partial clones are enough: the collectors read trees and blobs through `git`, so
`--filter=blob:none --no-checkout` fetches objects on demand and keeps the checkout
small.

```bash
mkdir -p corpora
git clone --filter=blob:none --no-checkout https://github.com/pallets/flask      corpora/flask
git clone --filter=blob:none --no-checkout https://github.com/django/django     corpora/django
git clone --filter=blob:none --no-checkout https://github.com/git/git           corpora/git
git clone --filter=blob:none --no-checkout https://github.com/kubernetes/website corpora/k8s
git clone --filter=blob:none --no-checkout https://github.com/python/cpython    corpora/cpython
git clone --filter=blob:none --no-checkout https://github.com/bitcoin/bips      corpora/bips

git -C corpora/flask   switch --detach 49943b5a94413a530761350f04e896f76e8d620e
git -C corpora/django  switch --detach c896b3e536e55ca6cf55515b236ba11cfda072b0
git -C corpora/git     switch --detach 777489f9e09c8d0dd6b12f9d90de6376330577a2
git -C corpora/k8s     switch --detach cd5dc586db87bc80666a54ce7ba113e19b062b91
git -C corpora/cpython switch --detach 60403a5409ff2c3f3b07dd2ca91a7a3e096839c7
git -C corpora/bips    switch --detach 0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814
```

| cohort | pathspec | window / cohort | revisions | documents | dataset manifest SHA-256 |
|---|---|---:|---:|---:|---|
| flaskdocs | `docs/` + `.rst` | 400 / 60 | 609 | 38 | `afd3f992b3cb0e602c50d6e823b764b412931c5f09467011ce02188fd6f4e588` |
| djangodocs | `docs/` + `.txt` | 900 / 160 | 621 | 159 | `840b374436bfa1d5367e487395b2534db8e909c1d64a27eb845144e636fe9efe` |
| gitdocs | `Documentation` | 800 / 160 | 667 | 160 | `bc37ab840d0cdc16753cb1bf3945657fe85de671cefe13f2376d8409241d6404` |
| k8sdocs | `content/en/docs` | 800 / 160 | 378 | 141 | `971413e777598b0f084c901dac6910dd3b790b5d4be0f1ff12e30109108ef8a3` |
| cpython | `Doc/library` | 400 / 80 | 355 | 80 | `b385e695dd75995df21ee467c3c2bec67415a27300446c0bffdc24c3e76eac83` |
| bips | `bip-*.mediawiki`/`.md` | 400 / 80 | 395 | 80 | `4108f00c68c7c62c…` (full value in `validation/cohort_manifest.json`) |
| ap-74364 | NewsEdits AP derived text | all eligible (target 100,000) | 74,364 | 12,841 | `e12f3c397333e78a5ab3394dbb119bbab95985161e53dadf9eef71b6b5508319` |

Selection is the frozen R129/R132 rule (last *W* first-parent path-touch commits,
salted-SHA256 cohort from the earliest commit's tree, paths missing from any
observed snapshot excluded and reported). It is not tuned per corpus.

## The AP (NewsEdits) cohort

The AP cohort is a public Google Drive artifact, so it *is* acquirable; R237's
report said it was unavailable because the data had not been fetched, not because
it was restricted. Acquire and verify it with:

```bash
.venv/bin/pip install gdown
.venv/bin/python validation/acquire_ap.py --out corpora/ap \
    --receipt validation/evidence/ap-acquisition.json
```

That picks the single `matched-sentences/ap-matched-sentences.db.gz` in the
upstream folder (file id `17hPEVAkTPb72vFSKhhX-v342JkDExUHZ`), decompresses it and
**fails closed** unless the decompressed database hashes to
`005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e`, the
`SOURCE_SHA` frozen in `experiments/round-138/news_retrieval.py`. Observed at R238:
184,920,586 B gzip -> 425,648,128 B database, 12,841 eligible articles, 74,364
versions, 2,385,991 sentence rows. Only that receipt is committed; the database
stays in gitignored `corpora/`.

`experiments/round-136/download_source.py` is the historical collector. It passes
`remaining_ok=`, which gdown 6.x removed, so it raises `TypeError` against the
current package; `validation/acquire_ap.py` is the version that works, and it also
adds the identity assertion the historical script did not make.

Then `make -f artifact/Makefile ap` (or `make reproduce-all`, which runs AP when
the database is present and exits **3** when it is not). The run needs about an
hour and a temp directory of roughly 1 GB for the four archives plus the scratch
database.

Do not redistribute the NewsEdits text: it derives from copyrighted wire stories.
Download it from the upstream release and keep it outside the repository.
