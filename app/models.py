from pydantic import BaseModel

class OCRDatum(BaseModel):
    index: int
    poly: list[list[float]]
    orientation: str
    text: str

class OCRResponse(BaseModel):
    orientation: str
    data: list[OCRDatum]
