---
title: "Test In-Place Updates"
description: "In-place update smoke and E2E tests"
related_topics:
  - /explanation/in-place-updates
  - /how-to/testing/run-tests.md
  - /explanation/github-workflows.md
  - /reference/testing/developing-tests.md
github_org: gardenlinux
github_repo: gardenlinux
github_source_path: docs/how-to/testing/test-inplace-updates.md
github_target_path: docs/how-to/testing/test-inplace-updates.md
---

# Test In-Place Updates

## Smoke test

[`tests/integration/boot/test_inplace_update.py`](https://github.com/gardenlinux/gardenlinux/blob/main/tests/integration/boot/test_inplace_update.py)
runs on every booted `_usi` image. It publishes the booted UKI as
`<major>.<minor>.99` to a local registry
([`oci_test_registry`](https://github.com/gardenlinux/gardenlinux/blob/main/tests/plugins/oci_test_registry.py))
and runs `gardenlinux-update` against it. No reboot.

```bash
./test --test-args "-k inplace -v" .build/kvm-gardener_prod_usi-amd64-today-local.raw
```

## E2E test

[`tests/util/run_inplace_update_e2e.sh`](https://github.com/gardenlinux/gardenlinux/blob/main/tests/util/run_inplace_update_e2e.sh)
boots the published image of the old version in QEMU, updates it against the
registry, reboots and checks the new version is booted and blessed.

```bash
cd tests
./util/run_inplace_update_e2e.sh --to-version 2150.16.0 --cname kvm-gardener_prod_usi --arch amd64
```

`--from-version` defaults to the previous published version of the same major.

[`manual_release.yml`](https://github.com/gardenlinux/gardenlinux/blob/main/.github/workflows/manual_release.yml)
runs it via
[`test_inplace_update.yml`](https://github.com/gardenlinux/gardenlinux/blob/main/.github/workflows/test_inplace_update.yml)
after `publish_ghcr` for `minor != 0`, for all `_usi` + `_fwcfg` kvm flavors.

## Related topics

<RelatedTopics />
