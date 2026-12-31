# CHANGELOG

<!-- version list -->

## v0.6.8 (2026-12-31)

### Bug Fixes

- Treat a cut-short copy of an unnumbered file of the same size as one copy
  ([`9d10fad`](https://github.com/m7kvqbe1/slsk-search/commit/9d10fad2ed11dc6a1d453027f42c31f0f1a923a4))


## v0.6.7 (2026-12-29)

### Bug Fixes

- Treat same-size files at the same track position as one copy
  ([`727f8df`](https://github.com/m7kvqbe1/slsk-search/commit/727f8df7788d2ec4a10b34619d9b816b5d879b7e))


## v0.6.6 (2026-12-28)

### Bug Fixes

- Treat a disc-one prefix as the same track number when spotting duplicate copies
  ([`4bf5164`](https://github.com/m7kvqbe1/slsk-search/commit/4bf5164206f03496b1ebf50a6b4eb88d29c370da))


## v0.6.5 (2026-12-28)

### Bug Fixes

- Treat repeated copy numbers on an unnumbered track as one copy
  ([`31139c9`](https://github.com/m7kvqbe1/slsk-search/commit/31139c99c94ecc5f011b9bed8d26e08a12ece6f5))


## v0.6.4 (2026-12-25)

### Bug Fixes

- Fetch identical unnumbered copies of a track once
  ([`43ceb58`](https://github.com/m7kvqbe1/slsk-search/commit/43ceb583a272500285f72a099f215070e0e39ec0))


## v0.6.3 (2026-12-23)

### Bug Fixes

- Remember a source queued the request so a restart keeps the queued timeout
  ([`d470027`](https://github.com/m7kvqbe1/slsk-search/commit/d47002727f995a4d4ee52dbe855dbefc29a82c6a))


## v0.6.2 (2026-12-23)

### Bug Fixes

- Require a one-word artist to open a name in the parent folder too
  ([`18a594b`](https://github.com/m7kvqbe1/slsk-search/commit/18a594bc4ed9a8697c0efe9cce5e45f1286b442e))


## v0.6.1 (2026-12-23)

### Bug Fixes

- Start the stall clock when a queued source sends its first bytes
  ([`528bcb2`](https://github.com/m7kvqbe1/slsk-search/commit/528bcb28020bbc734f1adf2477d95efbad9b629c))


## v0.6.0 (2026-12-23)

### Features

- Wait up to 6 hours for a source that has put the request in its upload queue
  ([`4a13f0b`](https://github.com/m7kvqbe1/slsk-search/commit/4a13f0b0a8f481d635a5fd9a09b9d313efa3ec08))


## v0.5.1 (2026-12-22)

### Bug Fixes

- Reject a folder that names another of the label's catalogue numbers
  ([`cd3abd1`](https://github.com/m7kvqbe1/slsk-search/commit/cd3abd16df307a5c0ddfd304405083349c4427d0))


## v0.5.0 (2026-12-22)

### Features

- Answer bot checks that ask for a word and search again for that user's releases
  ([`8ea49aa`](https://github.com/m7kvqbe1/slsk-search/commit/8ea49aadefc9c00d048f7920bcde6a10017c32a4))


## v0.4.0 (2026-12-21)

### Features

- Keep searching for every release by default instead of giving up after 8 searches
  ([`c3d1264`](https://github.com/m7kvqbe1/slsk-search/commit/c3d126408d67911534e13ce0d0538937f7774b79))


## v0.3.7 (2026-12-21)

### Bug Fixes

- Match any of a release's several catalogue numbers in the folder path
  ([`df45675`](https://github.com/m7kvqbe1/slsk-search/commit/df456755c7dc5fecdb5af13d7e0f298a69ff8a5b))

- Search for each of a release's several catalogue numbers separately
  ([`02f5eb9`](https://github.com/m7kvqbe1/slsk-search/commit/02f5eb96832529482fa2c122aeab4727f6693634))


## v0.3.6 (2026-12-21)

### Bug Fixes

- Match a named artist's untitled release by its catalogue number in the path
  ([`c3407ce`](https://github.com/m7kvqbe1/slsk-search/commit/c3407ceb174c22eeab1a7a6ab684748bd1ec15a2))


## v0.3.5 (2026-12-21)

### Bug Fixes

- Match a various release titled by its catalogue number when the folder has that number and year
  ([`fa237a2`](https://github.com/m7kvqbe1/slsk-search/commit/fa237a28091e3e44ef965a98f6168aa697d21d81))


## v0.3.4 (2026-12-20)

### Bug Fixes

- Don't take the album an EP came from for the EP
  ([`4568210`](https://github.com/m7kvqbe1/slsk-search/commit/45682103169427762c2fe843eacef805ac536d87))


## v0.3.3 (2026-12-19)

### Bug Fixes

- Don't take a later remix or a record featuring the artist for the original
  ([`0945a95`](https://github.com/m7kvqbe1/slsk-search/commit/0945a953389b3f07c3a5b9443e0df3301dafb56a))


## v0.3.2 (2026-12-19)

### Bug Fixes

- Don't take sound clips from a video editor's folder for a release
  ([`34c2b24`](https://github.com/m7kvqbe1/slsk-search/commit/34c2b2421d86f6a100c260a59fd175a908c164e9))


## v0.3.1 (2026-12-19)

### Bug Fixes

- Keep looking for a fuller copy of any release that arrives as a single file
  ([`3cf4356`](https://github.com/m7kvqbe1/slsk-search/commit/3cf4356b868d82534ba7620896a2c44ae5702399))


## v0.3.0 (2026-12-19)

### Bug Fixes

- Accept a folder named by the catalogue number and full title when the artist is missing
  ([`8688068`](https://github.com/m7kvqbe1/slsk-search/commit/8688068d96b0161b98a6362e842814f233034d66))

- Keep taking turns between search wordings after a release is given up
  ([`53a9e3b`](https://github.com/m7kvqbe1/slsk-search/commit/53a9e3bad1897a15941e524e75e5741e8d165a19))

### Features

- Search for a distinctive catalogue number as well as the artist and title
  ([`de3db91`](https://github.com/m7kvqbe1/slsk-search/commit/de3db91a0ebba9d1f16f0e8608c09e4b0e594377))


## v0.2.14 (2026-12-19)

### Bug Fixes

- Count a copy with only side A of a record as partial
  ([`088ad43`](https://github.com/m7kvqbe1/slsk-search/commit/088ad4323206df4511b9ced076b822da3996b10a))


## v0.2.13 (2026-12-18)

### Bug Fixes

- Don't take a one-word artist from a longer name in the parent folder
  ([`6704e9e`](https://github.com/m7kvqbe1/slsk-search/commit/6704e9eda725626d6c8716c18d833f3f7172bb87))


## v0.2.12 (2026-12-18)

### Bug Fixes

- Spot skipped tracks and sides behind a prefix every file name shares
  ([`c13d426`](https://github.com/m7kvqbe1/slsk-search/commit/c13d426157b6f0aa061b57b5042b4da3827c1595))


## v0.2.11 (2026-12-18)

### Bug Fixes

- Give up on a folder listing that never returns so downloads keep starting
  ([`3cdbf3f`](https://github.com/m7kvqbe1/slsk-search/commit/3cdbf3f713a8d37f897b460cc02001d74e233358))

### Documentation

- Add CI, release, licence and tooling badges to the README
  ([`e4db9ad`](https://github.com/m7kvqbe1/slsk-search/commit/e4db9ad3db270697b621665cde72715abf9269e6))


## v0.2.10 (2026-12-18)

### Bug Fixes

- Never take a folder from someone's unfinished downloads
  ([`43f0c64`](https://github.com/m7kvqbe1/slsk-search/commit/43f0c643cc1473cd22c2fb5cbcbafc8ff092c14f))

### Chores

- Describe the project as the downloader it is
  ([`5315841`](https://github.com/m7kvqbe1/slsk-search/commit/5315841d7f5710a3848126442ee9754c29824ba7))

- License under GPL-3.0-or-later, as aioslsk is
  ([`cd35687`](https://github.com/m7kvqbe1/slsk-search/commit/cd35687df3df119d5987a90cb7acba20f76103c2))

### Documentation

- Ask users to share something back
  ([`2f2faeb`](https://github.com/m7kvqbe1/slsk-search/commit/2f2faebdc75ad8fe721ffe8807ce03e70415452b))


## v0.2.9 (2026-12-18)

### Bug Fixes

- Stop extra searches while nothing is due from counting toward giving up
  ([`675c7d3`](https://github.com/m7kvqbe1/slsk-search/commit/675c7d38675ee9ccd97c45e2ff3c562aae47926d))

### Documentation

- Add requirements, configuration, file layout and refusals to the README
  ([`1a61c01`](https://github.com/m7kvqbe1/slsk-search/commit/1a61c01dbd73cadac07f0f0331966f09d28982c2))


## v0.2.8 (2026-12-17)

### Bug Fixes

- Never take a folder inside a sample library as a release
  ([`cd0ef7d`](https://github.com/m7kvqbe1/slsk-search/commit/cd0ef7db2ca65488aef9171dcef986d21de0a585))


## v0.2.7 (2026-12-17)

### Bug Fixes

- Treat a copy that skips vinyl side positions as partial
  ([`c4e7b13`](https://github.com/m7kvqbe1/slsk-search/commit/c4e7b135fad4c1b7a7ed40398ae67f2c7b018726))


## v0.2.6 (2026-12-16)

### Bug Fixes

- Search due releases in the order they came due so partial copies aren't starved
  ([`8558f87`](https://github.com/m7kvqbe1/slsk-search/commit/8558f870fca47a316dd53a9866d08598316e1ece))


## v0.2.5 (2026-12-16)

### Bug Fixes

- Treat a lone file that isn't the title track as a partial copy
  ([`e198487`](https://github.com/m7kvqbe1/slsk-search/commit/e198487ca66d7d47550f54d9207446bbcfc83d84))


## v0.2.4 (2026-12-16)

### Bug Fixes

- Treat an EP that arrives as a single file as partial
  ([`7b552e8`](https://github.com/m7kvqbe1/slsk-search/commit/7b552e821114903527883a848e8707957b58f7e6))


## v0.2.3 (2026-12-16)

### Bug Fixes

- Leave out tracks too small to be audio when looking for a fuller copy
  ([`ce42a2e`](https://github.com/m7kvqbe1/slsk-search/commit/ce42a2ec6955f5228cdbecf97ee07785fc7b4a1a))


## v0.2.2 (2026-12-16)

### Bug Fixes

- Treat a copy with an audio file too small to hold a track as partial
  ([`e92d990`](https://github.com/m7kvqbe1/slsk-search/commit/e92d990169a2e21985f1d14e1091f8af8b8114c8))


## v0.2.1 (2026-12-16)

### Bug Fixes

- Give up on a search that never returns so the search loop carries on
  ([`72356bd`](https://github.com/m7kvqbe1/slsk-search/commit/72356bda2865406ef639b11c784101187d8284d0))


## v0.2.0 (2026-12-16)

### Build System

- Commit uv.lock in releases without attaching it as a download
  ([`f6c241d`](https://github.com/m7kvqbe1/slsk-search/commit/f6c241db7722b22513bfe3d48862c2fdab17ea77))

### Documentation

- Use made-up names in the agent playbook and bring it up to date
  ([`3ba8d65`](https://github.com/m7kvqbe1/slsk-search/commit/3ba8d65e3915b301cfc89aea6a65e5890d85a221))

### Features

- Keep searching for missing releases while no search is due
  ([`53b890e`](https://github.com/m7kvqbe1/slsk-search/commit/53b890e8e6e3d0283dce23552f4f2d9aee81aaef))


## v0.1.1 (2026-12-16)

### Bug Fixes

- Wait to search again when a search only finds folders already tried
  ([`a132017`](https://github.com/m7kvqbe1/slsk-search/commit/a1320172e7731e6240de64e4689c418d93c72b7c))

### Build System

- Add a commit-msg hook that runs commitlint
  ([`ffba3db`](https://github.com/m7kvqbe1/slsk-search/commit/ffba3dbd9d16b17b4b2827e076aba7f951f1f227))

- Configure semantic-release
  ([`7d774c8`](https://github.com/m7kvqbe1/slsk-search/commit/7d774c8ff70fb5a7bf3c304f7d94f49ca88d6378))

### Continuous Integration

- Check commit messages follow Conventional Commits
  ([`f4f92d5`](https://github.com/m7kvqbe1/slsk-search/commit/f4f92d5192fe30388e3f995915d2b7402f60ae00))

- Fail while fixup commits are waiting to be squashed
  ([`e1bdff3`](https://github.com/m7kvqbe1/slsk-search/commit/e1bdff3d1483b59ac147492b8c8d68d59cd3f3ba))

- Pin setup-uv to a published version
  ([`1cd1762`](https://github.com/m7kvqbe1/slsk-search/commit/1cd1762249522bfa18c847ca6199955705dd2b1d))

- Run linters and tests, and release from main
  ([`ab9346f`](https://github.com/m7kvqbe1/slsk-search/commit/ab9346f944a7769241e31793c4801729b5f30d4e))

### Documentation

- Describe commit conventions and releases
  ([`f46823f`](https://github.com/m7kvqbe1/slsk-search/commit/f46823f58f9e696141ea08758f0d742b4605419b))

- Explain how to turn on the commit-msg hook
  ([`de3ef06`](https://github.com/m7kvqbe1/slsk-search/commit/de3ef062454a45d0ce01addc608121f244cb1f66))

- Mention the commit message and fixup checks
  ([`6b6f289`](https://github.com/m7kvqbe1/slsk-search/commit/6b6f28951e3253b55f6300ec47066bddd7006ad5))

- Use made-up releases in the decision rules
  ([`cbe7ffb`](https://github.com/m7kvqbe1/slsk-search/commit/cbe7ffbc358420be591ed0bc43218dbf9e198fb0))


## v0.1.0 (2026-12-16)

- Initial Release
