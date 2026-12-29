"""Keep every test run away from real clrCAT data."""
import atexit
import os
import shutil
import tempfile

_scratch = tempfile.mkdtemp(prefix="clr-pytest-")
os.environ["CLR_DATA"] = os.path.join(_scratch, "data")
os.environ.pop("ROSEWOOD_APP_DATA_DIR", None)
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
atexit.register(shutil.rmtree, _scratch, True)
