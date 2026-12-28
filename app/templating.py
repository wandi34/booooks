import time
from pathlib import Path

from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
# Changes with every start, so browsers load the current CSS and JavaScript after an update.
templates.env.globals["static_version"] = int(time.time())
