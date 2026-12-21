from pydantic import BaseModel, ConfigDict


class StatusBase(BaseModel):
    nombre_estado: str

class StatusCreate(StatusBase):
    pass

class StatusResponse(StatusBase):
    id_estado: int

    model_config = ConfigDict(from_attributes=True)
