# Curated native TIS/TIIS engines

The native engine sources implement the curated SP2SP LF9 branch and historical research extensions. Build for the current platform with:

```sh
bash tool/native/BUILD_NATIVE.sh
```

Run this from the repository root with a C++23 compiler, Make and Boost.Filesystem installed. Z3 is also needed to solve generated SMT formulas. The historical native validation scripts and fixtures are retained; superseded version-specific package launchers and checksum manifests are omitted.

The separately built archive-derived engine is in ../bmc_archive. See the root README and NOTICE for usage and redistribution status.
