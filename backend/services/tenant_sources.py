"""What the media and presentation sources of a company have in common.

Both walk the company's active crawl folders and uploads and keep a file only when it
really lies inside the folder it was listed in. That containment check is the one rule
here: a listed path that resolves outside its folder -- through ``..`` or a link -- or
that is not a regular file is never served. Doing it once per folder, instead of
re-resolving the folder for every listed file, is most of what a large tenant's source
list costs.
"""

import os
from pathlib import Path
from typing import Optional, Union

PathLike = Union[str, Path]


def real_folder(folder: PathLike) -> str:
    """A folder resolved once, for any number of contained() checks against it."""
    return os.path.realpath(os.fspath(folder))


def contained(folder_real: str, relative: PathLike) -> Optional[str]:
    """The resolved path of `relative` under the already-resolved `folder_real`, or None
    when it escapes the folder or is not a regular file."""
    if not relative:
        return None
    path = os.path.realpath(os.path.join(folder_real, os.fspath(relative)))
    if path != folder_real and not path.startswith(folder_real.rstrip(os.sep) + os.sep):
        return None
    return path if os.path.isfile(path) else None
