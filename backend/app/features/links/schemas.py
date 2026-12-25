from pydantic import BaseModel, HttpUrl


class LinkRequest(BaseModel):
    url: HttpUrl  # http or https only
