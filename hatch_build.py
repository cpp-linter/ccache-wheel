"""How the ccache wheels are built: hatch-prebuilt does the work, this file
says where the files come from.

Each wheel holds the official ccache binary for one platform, unchanged, its
man page and license files. The archives are checked against their minisign
signature and the ccache release key before anything is used.

Pick the platform with CCACHE_PLATFORM (one of `python hatch_build.py
platforms`); without it, the platform of the build machine is used:

    CCACHE_PLATFORM=windows-x86_64 python -m build --wheel

`python hatch_build.py source DIR` saves the signed ccache source archive,
which every release ships next to the wheels (GPL-3.0-or-later).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from hatch_prebuilt import (
    Platform,
    Recipe,
    Staged,
    cached_download,
    extract,
    verify_minisign,
)

DOWNLOAD_URL = "https://github.com/ccache/ccache/releases/download/v{version}/{name}"
# Release signing key published on https://ccache.dev/download.html
# (also https://ccache.dev/minisign.pub, key id 7C55E705DB25EF17).
MINISIGN_PUBLIC_KEY = "RWQX7yXbBedVfI4PNx6FLdFXu9GHUFsr28s4BVGxm4BeybtnX3P06saF"


def linux(arch: str, tag: str, elf: str = "") -> Platform:
    """A Linux wheel from the upstream musl static build, which runs on any
    Linux (old glibc distributions and Alpine alike), so one wheel serves both
    the manylinux and the musllinux tags."""
    return Platform(
        f"linux-{arch}-musl-static",
        tag,
        f"elf-{elf or arch}",
        "linux",
        "arm64" if arch == "aarch64" else arch,
        {"archive": "tar.gz"},
    )


class Ccache(Recipe):
    name = "ccache"
    version_file = "ccache_version.txt"
    platform_variable = "CCACHE_PLATFORM"
    platforms = (
        # The macOS binary is universal (x86_64 10.15+, arm64 11.0+).
        Platform(
            "darwin",
            "macosx_10_15_x86_64.macosx_11_0_arm64.macosx_10_15_universal2",
            "macho-universal",
            "macos",
            "universal",
            {"archive": "tar.gz"},
        ),
        linux(
            "x86_64", "manylinux_2_17_x86_64.manylinux2014_x86_64.musllinux_1_1_x86_64"
        ),
        linux(
            "aarch64",
            "manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64",
        ),
        # uv only accepts manylinux_2_31 or newer for riscv64, the first glibc
        # with a manylinux image for it.
        linux("riscv64", "manylinux_2_31_riscv64.musllinux_1_1_riscv64"),
        linux("s390x", "manylinux_2_17_s390x.manylinux2014_s390x.musllinux_1_1_s390x"),
        Platform(
            "windows-x86_64",
            "win_amd64",
            "pe-x86_64",
            "windows",
            "x86_64",
            {"archive": "zip"},
        ),
    )

    def download(self, version: str, name: str) -> bytes:
        """Download an upstream file and check its minisign signature."""
        url = DOWNLOAD_URL.format(version=version, name=name)
        data = cached_download(url, self.cache / name)
        minisig = cached_download(f"{url}.minisig", self.cache / f"{name}.minisig")
        verify_minisign(data, name, minisig, MINISIGN_PUBLIC_KEY)
        return data

    def stage(self, platform: Platform, version: str) -> Staged:
        upstream = self.upstream_version(version)
        stem = f"ccache-{upstream}-{platform.name}"
        kind = platform.extra["archive"]
        files = extract(self.download(upstream, f"{stem}.{kind}"), kind, stem)
        if "GPL-3.0.txt" not in files:  # the Windows archive has no copy
            source = self.download(upstream, f"ccache-{upstream}.tar.gz")
            files["GPL-3.0.txt"] = extract(source, "tar.gz", f"ccache-{upstream}")[
                "GPL-3.0.txt"
            ]
        binary = f"ccache{platform.exe}"
        return Staged(
            scripts={binary: files[binary]},
            licenses={
                name: files[name]
                for name in ("GPL-3.0.txt", "LICENSE.md")
                if name in files
            },
            data={"share/man/man1/ccache.1": files["ccache.1"]}
            if "ccache.1" in files
            else {},
        )

    def commands(self):
        def source(args: list[str]) -> int:
            upstream = self.upstream_version(self.wheel_version())
            name, out = f"ccache-{upstream}.tar.gz", Path(args[0])
            out.mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(self.download(upstream, name))
            shutil.copyfile(self.cache / f"{name}.minisig", out / f"{name}.minisig")
            return 0

        return {"source": source}


RECIPE = Ccache(Path(__file__).parent)
get_metadata_hook, get_build_hook = RECIPE.hooks()

if __name__ == "__main__":
    raise SystemExit(RECIPE.main())
