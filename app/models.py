from typing import Literal
from pydantic import BaseModel

DocumentOrientation = Literal["auto", "0", "90", "180", "270"]


class OCRDatum(BaseModel):
    index: int
    poly: list[list[float]]
    orientation: str
    text: str

class OCRResponse(BaseModel):
    orientation: str
    data: list[OCRDatum]
