"""Where a module's documents live, and which source each one describes.

Every path here is relative to the Zikaron root in POSIX form — the form `zikaron-source` declares
and a search reports — so a document's location and its link can be compared as strings.
"""

import os
import re
from dataclasses import dataclass
from typing import Final

DOCUMENT_SUFFIX: Final = ".md"
README_NAME: Final = "README.md"

#: Claude Code refuses a subagent's `Write` of a Markdown file whose name begins with one of these
#: words, in any case (`research/planner-allow-rule.md`), so the document of a source so named —
#: leading underscores aside — takes one more leading underscore than the source has, which keeps
#: `report.py` and `_report.py` in one directory from sharing a document.
_REFUSED_NAME: Final = re.compile(r"_*(?:report|summary|findings|analysis)", re.IGNORECASE)
_ESCAPE: Final = "_"


def path_order(path: str) -> bytes:
    """The sort key for path order: the bytes of the root-relative POSIX path.

    Bytes rather than the string, because a path the filesystem could not decode carries surrogate
    escapes, which sort apart from the bytes they stand for.
    """
    return os.fsencode(path)


def _joined(directory: str, name: str) -> str:
    if not name:
        return directory
    return f"{directory}/{name}" if directory else name


def _under(path: str, directory: str) -> bool:
    return not directory or path == directory or path.startswith(f"{directory}/")


@dataclass(frozen=True, slots=True)
class Layout:
    """The documents directory and the module, both relative to the Zikaron root.

    `module` is empty for the root itself. `documents` is never empty, and may begin with `..`.
    """

    documents: str
    module: str

    @property
    def module_documents(self) -> str:
        """The directory holding this module's documents and its README."""
        return _joined(self.documents, self.module)

    @property
    def readme(self) -> str:
        """The module README's path."""
        return _joined(self.module_documents, README_NAME)

    def source(self, module_relative: str) -> str:
        """A source's root-relative path, from its path relative to the module."""
        return _joined(self.module, module_relative)

    def document_for(self, source: str) -> str:
        """Where the document describing `source` lives."""
        directory, _, name = source.rpartition("/")
        escape = _ESCAPE if _REFUSED_NAME.match(name) else ""
        return f"{self.documents}/{_joined(directory, escape + name)}{DOCUMENT_SUFFIX}"

    def source_for(self, document: str) -> str | None:
        """The source whose document lives at `document`, or `None` where that location is no
        source's — a `report.py.md` written before its name was escaped, say. `document` is one of
        this module's, so it lies under the documents directory and has the suffix."""
        relative = document[len(self.documents) + 1 : -len(DOCUMENT_SUFFIX)]
        directory, _, name = relative.rpartition("/")
        names = (name[len(_ESCAPE) :], name) if name.startswith(_ESCAPE) else (name,)
        for candidate in names:
            source = _joined(directory, candidate)
            if self.document_for(source) == document:
                return source
        return None

    def holds_documents(self, source: str) -> bool:
        """Whether a root-relative path lies in the documents directory, which is never a source."""
        return _under(source, self.documents)

    @property
    def documents_contain_module(self) -> bool:
        """Whether the module lies in the documents directory, where it could hold no source."""
        return _under(self.module, self.documents)
