# Interface fonts

The browser interface is set in Libertinus Serif, Libertinus Sans and Inconsolata, the type families of the ACM `acmart` LaTeX class (Linux Libertine, Linux Biolinum and Inconsolata), so that screenshots sit next to the text of a paper without a change of typeface. The files are served by the local server; the interface loads nothing from the network.

| File | Family, style | Upstream version |
| --- | --- | --- |
| `LibertinusSerif-Regular.woff2`, `-Italic`, `-SemiBold`, `-Bold` | Libertinus Serif | 7.051 |
| `LibertinusSans-Regular.woff2`, `-Italic`, `-Bold` | Libertinus Sans | 7.051 |
| `Inconsolata.woff2` | Inconsolata, variable weight 400-700 at normal width | 3.001 |

The fonts are licensed under the SIL Open Font License 1.1, not under the license of TimeSec-K: see `OFL-Libertinus.txt` and `OFL-Inconsolata.txt`. Each file is a subset of the upstream font (Latin, Greek and the mathematical symbols the interface uses) converted to WOFF2 with fontTools; glyph outlines and font names are unchanged.

Upstream sources: <https://github.com/googlefonts/libertinus> and <https://github.com/googlefonts/Inconsolata>, taken from the `ofl/` directory of <https://github.com/google/fonts>.
