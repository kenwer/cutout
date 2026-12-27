"""QObjects that expose core logic to QML.

Importing this package registers every QML type. A new module must be imported
here, otherwise QML cannot find its types.
"""

from cutout.viewmodels.app_view_model import AppViewModel

__all__ = ["AppViewModel"]
