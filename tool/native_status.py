"""One wording for the case that the optional C++ engines have not been built."""

NOT_BUILT = (
    "The native engines are not built in this copy. Run 'make native' in the source "
    "folder (it needs a C++ compiler and Z3), then press Refresh. The guided "
    "demonstration, the Studio, the Timed Epistemic Lab and the Verify · DBM tab "
    "work without them."
)


class EnginesNotBuilt(RuntimeError):
    """Raised instead of a generic error, so that the interface can say what to do."""

    def __init__(self):
        super().__init__(NOT_BUILT)
