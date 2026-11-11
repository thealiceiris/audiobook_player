class AudiobookError(Exception):
    """An error with a message meant for the person using the tool."""


class UnsupportedFormatError(AudiobookError):
    pass


class ScannedPdfError(AudiobookError):
    pass


class DrmError(AudiobookError):
    pass
