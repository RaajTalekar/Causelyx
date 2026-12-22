"""Focused reproduction of a real PySnooper file-output bug."""

import os
import sys


def get_write_function(output):
    """Return a function that writes trace text to stderr, a path, or a stream."""
    if output is None:
        def write(text):
            sys.stderr.write(text)
    elif isinstance(output, (os.PathLike, str)):
        def write(text):
            # BUG: this should open `output`; the undefined name crashes at runtime.
            with open(output_path, "a") as output_file:
                output_file.write(text)
    else:
        def write(text):
            output.write(text)

    return write
