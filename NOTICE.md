# Ownership, license and provenance

TimeSec-K is owned and maintained by Agnieszka M. Zbrzezny (<aga.zbrzezny@gmail.com>) and is released under the BSD 3-Clause License; see [LICENSE](LICENSE).

TimeSec-K builds on the timed-security-protocol and interpreted-systems research lineage described in [the scope document](docs/scope.md). The C++ engine sources under `tool/native/src/` and `tool/bmc_archive/` derive from the BMC4EMTL/BMC4TimeSec code base. Their file headers refer to "the file LICENSE", which is the license file of this repository. In each engine directory, `efoform.cc`, `efoform.h`, `genphil.cc` and `genphilosophersEFEG.cc` are marked "Author: Andrzej Zbrzezny (c) 2006".

## Third-party material

The browser interface is set in Libertinus Serif, Libertinus Sans and Inconsolata. The font files in `tool/web/fonts/` are subsets of the upstream fonts and are distributed under the SIL Open Font License 1.1, not under the license of TimeSec-K; the license texts and sources are in [that directory](tool/web/fonts/README.md).
