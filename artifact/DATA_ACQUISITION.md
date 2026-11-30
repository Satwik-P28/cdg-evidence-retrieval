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

## The AP (NewsEdits) cohort, and why it is not re-executed here

`experiments/round-136/download_source.py` selects one public NewsEdits artifact
(`ap-matched-sentences.db[.gz]`) from a Google Drive folder, using `gdown`, and
records the file id in `source.json`. The 74,364-revision run needs that database,
about an hour of the original runner, and several GB of workspace; none of it is
available in this verification environment.

Consequences, stated in the evidence report:

* the `ap-74364` input identity (`e12f3c39…`) and its two-arm receipt set are
  verified as committed artifacts, **not** re-derived;
* no AP number in this artifact is presented as newly executed;
* `make reproduce-all` exits nonzero and says so rather than substituting a
  smaller proxy cohort for the full one.

Do not redistribute the NewsEdits text: it derives from copyrighted wire stories.
Download it from the upstream release and keep it outside the repository.
