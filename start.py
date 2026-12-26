import os
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
if (root / "PySide6").exists():
    os.environ["QT_PLUGIN_PATH"] = str(root / "PySide6/plugins")
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(root / "PySide6/plugins/platforms")
    os.environ.pop("QT_QPA_PLATFORM", None)
from gui import main

if __name__ == "__main__":
    main()
