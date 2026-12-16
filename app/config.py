from pathlib import Path
from typing import Annotated

from pydantic import Field
from pydantic_settings import BaseSettings

class Settings(BaseSettings):

    REQUIRE_AUTH: bool = False
    AUTH_TOKEN: str = "dummy"
    
    DEVICE: Annotated[str, Field(pattern=r"^(cpu|gpu(:[0-9]+)?)$")] = "cpu"
    
    KETAB_MODEL_DIR: Path | None = None

    THREAD_NUM: int = Field(default=2, ge=1)
    MAX_QUEUE_SIZE: int = Field(default=32, ge=1)
    
    DET_MODEL: str = "PP-OCRv6_medium_det"
    
    ORIENTATION_MODEL: str = "PP-LCNet_x1_0_doc_ori"
    
    REC_MODEL: str = "arabic_PP-OCRv5_mobile_rec"
    
    class Config:
        env_file = ".env"

settings = Settings()
