"""Who is asking: the random ID the extension makes when it is installed. There is no login, so this ID is the user."""
import uuid
from typing import Annotated

from fastapi import Header

InstallId = Annotated[uuid.UUID, Header(alias="X-Install-ID")]  # a request without it is refused (422)
