import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
from util import inplace_update_e2e as e2e  # noqa: E402


def entry(cname, arch, version, features, legacy=False):
    if legacy:
        annotations = {
            "cname": f"{cname}-{arch}-{version}-deadbeef",
            "architecture": arch,
            "feature_set": ",".join(features),
        }
    else:
        annotations = {
            "io.gardenlinux.image.cname": cname,
            "org.opencontainers.image.architecture": arch,
            "io.gardenlinux.image.feature-set": ",".join(features),
            "cname": f"{cname}-{arch}-{version}-deadbeef",
        }
    return {
        "digest": f"sha256:{cname}-{arch}",
        "platform": {"architecture": arch, "os": "gardenlinux", "os.version": version},
        "annotations": annotations,
    }


USI = ["kvm", "_fwcfg", "_usi", "_unsigned"]
TRUSTED = ["kvm", "_fwcfg", "_usi", "_trustedboot"]
LEGACY = ["kvm", "_fwcfg"]
AWS_USI = ["aws", "_fwcfg", "_usi"]


def index(*entries):
    return {
        "manifests": [{"digest": "sha256:c", "platform": {"architecture": "amd64"}}]
        + list(entries)
    }


@pytest.mark.parametrize(
    "version,tags,expected",
    [
        (
            "2150.20.0",
            ["2150.19.0", "2150.18.0", "2150.20.0", "2150.21.0"],
            "2150.19.0",
        ),
        ("2150.20.0", ["2150.19.0", "2150.19.1", "2150.9.0"], "2150.19.1"),
        ("2150.20.0", ["1877.30.0", "2150.2.0", "2150.10.0"], "2150.10.0"),
        ("2150.20", ["2150.19.0", "2150.19", "nightly", "sha256-abc.sig"], "2150.19.0"),
        ("2150.1.0", ["2150.0.0", "1877.40.0"], "2150.0.0"),
    ],
)
def test_select_previous_version(version, tags, expected):
    assert e2e.select_previous_version(version, tags) == expected


def test_select_previous_version_none_available():
    with pytest.raises(LookupError):
        e2e.select_previous_version("2150.0.0", ["1877.30.0", "2150.0.0", "2150.1.0"])


def test_select_previous_version_rejects_non_numeric():
    with pytest.raises(ValueError):
        e2e.select_previous_version("today", ["2150.0.0"])


def test_index_entries_new_and_legacy_format():
    entries = e2e.index_entries(
        index(
            entry("kvm-gardener_prod_usi", "amd64", "2150.19.0", USI),
            entry("kvm-gardener_prod_usi", "arm64", "2150.17.0", USI, legacy=True),
        )
    )
    assert [(e["cname"], e["arch"], e["version"]) for e in entries] == [
        ("kvm-gardener_prod_usi", "amd64", "2150.19.0"),
        ("kvm-gardener_prod_usi", "arm64", "2150.17.0"),
    ]
    assert all("_usi" in e["features"] for e in entries)


def test_build_matrix_auto_selection():
    from_index = index(
        entry("kvm-gardener_prod_usi", "amd64", "1.1.0", USI, legacy=True),
        entry("kvm-gardener_prod_usi", "arm64", "1.1.0", USI, legacy=True),
        entry("kvm-gardener_prod", "amd64", "1.1.0", LEGACY, legacy=True),
        entry("aws-gardener_prod_usi", "amd64", "1.1.0", AWS_USI, legacy=True),
    )
    to_index = index(
        entry("kvm-gardener_prod_usi", "amd64", "1.2.0", USI),
        entry("kvm-gardener_prod_usi", "amd64", "1.2.0", USI),  # duplicate
        entry("kvm-gardener_prod_usi", "arm64", "1.2.0", USI),
        # new flavor, not available in the source version
        entry("kvm-gardener_prod_trustedboot", "amd64", "1.2.0", TRUSTED),
        # not USI
        entry("kvm-gardener_prod", "amd64", "1.2.0", LEGACY),
        # USI, but other platform
        entry("aws-gardener_prod_usi", "amd64", "1.2.0", AWS_USI),
    )
    assert e2e.build_matrix(from_index, to_index, ["kvm"], None, None) == {
        "include": [
            {"cname": "kvm-gardener_prod_usi", "arch": "amd64"},
            {"cname": "kvm-gardener_prod_usi", "arch": "arm64"},
        ]
    }
    assert e2e.build_matrix(from_index, to_index, None, ["amd64"], None) == {
        "include": [
            {"cname": "aws-gardener_prod_usi", "arch": "amd64"},
            {"cname": "kvm-gardener_prod_usi", "arch": "amd64"},
        ]
    }


def test_build_matrix_explicit_cnames():
    from_index = index(entry("kvm-gardener_prod", "amd64", "1.1.0", LEGACY))
    to_index = index(entry("kvm-gardener_prod", "amd64", "1.2.0", LEGACY))
    assert e2e.build_matrix(
        from_index, to_index, ["kvm"], None, ["kvm-gardener_prod"]
    ) == {"include": [{"cname": "kvm-gardener_prod", "arch": "amd64"}]}


def test_split_list():
    assert e2e.split_list("") is None
    assert e2e.split_list(None) is None
    assert e2e.split_list(" amd64, arm64 ") == ["amd64", "arm64"]
