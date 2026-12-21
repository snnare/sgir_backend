from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


# Schemas para Tipo de Evento de Auditoría
class TipoEventoBase(BaseModel):
    nombre_evento: str

class TipoEventoCreate(TipoEventoBase):
    pass

class TipoEventoResponse(TipoEventoBase):
    id_tipo_evento: int

    model_config = ConfigDict(from_attributes=True)

class UserMinResponse(BaseModel):
    email: str
    nombres: str
    apellidos: str

    model_config = ConfigDict(from_attributes=True)

# Schemas para Bitácora
class BitacoraBase(BaseModel):
    entidad_afectada: str
    id_entidad: int
    descripcion_evento: str
    id_usuario: int
    id_tipo_evento: int

class BitacoraCreate(BitacoraBase):
    pass

class BitacoraResponse(BitacoraBase):
    id_bitacora: int
    fecha_evento: datetime
    usuario: Optional[UserMinResponse] = None

    model_config = ConfigDict(from_attributes=True)
