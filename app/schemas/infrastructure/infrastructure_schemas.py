from pydantic import BaseModel, ConfigDict
from typing import Optional, List, Dict, Any
from datetime import datetime
from decimal import Decimal

# --- Catálogos ---

class NivelCriticidadBase(BaseModel):
    nombre_nivel: str
    descripcion: Optional[str] = None

class NivelCriticidadCreate(NivelCriticidadBase):
    pass

class NivelCriticidadResponse(NivelCriticidadBase):
    id_nivel_criticidad: int
    model_config = ConfigDict(from_attributes=True)

class TipoAccesoBase(BaseModel):
    nombre_tipo: str

class TipoAccesoCreate(TipoAccesoBase):
    pass

class TipoAccesoResponse(TipoAccesoBase):
    id_tipo_acceso: int
    model_config = ConfigDict(from_attributes=True)

class DBMSBase(BaseModel):
    nombre_dbms: str
    version: str
    descripcion: Optional[str] = None

class DBMSCreate(DBMSBase):
    pass

class DBMSResponse(DBMSBase):
    id_dbms: int
    model_config = ConfigDict(from_attributes=True)

# --- Particiones de Servidor ---

class ServidorParticionBase(BaseModel):
    path: str
    etiqueta: str

class ServidorParticionCreate(ServidorParticionBase):
    id_servidor: int

class ServidorParticionResponse(ServidorParticionBase):
    id_particion: int
    id_servidor: int
    fecha_registro: datetime
    model_config = ConfigDict(from_attributes=True)

# --- Servidor ---

class ServidorBase(BaseModel):
    nombre_servidor: str
    direccion_ip: str
    es_legacy: bool
    descripcion: Optional[str] = None
    monitoreo_host: Optional[bool] = False
    monitoreo_db: Optional[bool] = False
    id_nivel_criticidad: int
    id_estado_servidor: int
    model_config = ConfigDict(extra="forbid")

class ServidorCreate(ServidorBase):
    pass

class ServidorUpdate(BaseModel):
    nombre_servidor: Optional[str] = None
    direccion_ip: Optional[str] = None
    es_legacy: Optional[bool] = None
    descripcion: Optional[str] = None
    monitoreo_host: Optional[bool] = None
    monitoreo_db: Optional[bool] = None
    id_nivel_criticidad: Optional[int] = None
    id_estado_servidor: Optional[int] = None

class ServidorResponse(ServidorBase):
    id_servidor: int
    fecha_registro: datetime
    particiones: List[ServidorParticionResponse] = []
    model_config = ConfigDict(from_attributes=True)

# --- Credencial ---

class CredencialBase(BaseModel):
    usuario: str
    id_tipo_acceso: int
    id_estado_credencial: int
    id_servidor: int

class CredencialCreate(CredencialBase):
    password: str # Se recibirá en claro para encriptar

class CredencialUpdate(BaseModel):
    usuario: Optional[str] = None
    password: Optional[str] = None
    id_tipo_acceso: Optional[int] = None
    id_estado_credencial: Optional[int] = None
    id_servidor: Optional[int] = None

class CredencialResponse(CredencialBase):
    id_credencial: int
    fecha_creacion: datetime
    model_config = ConfigDict(from_attributes=True)

class CredencialEnriquecidaResponse(BaseModel):
    id_credencial: int
    usuario: str
    fecha_creacion: datetime
    id_servidor: int
    servidor_nombre: Optional[str] = None
    tipo: TipoAccesoResponse
    estado: Optional[BaseModel] = None # Usaremos un esquema genérico para el estado
    
    model_config = ConfigDict(from_attributes=True)

# Para el estado, usaremos uno simple
class EstadoSimpleResponse(BaseModel):
    id_estado: int
    nombre_estado: str
    model_config = ConfigDict(from_attributes=True)

class CredencialFullResponse(CredencialEnriquecidaResponse):
    estado: EstadoSimpleResponse
    model_config = ConfigDict(from_attributes=True)

# --- Instancia DBMS ---

class InstanciaBase(BaseModel):
    nombre_instancia: str
    puerto: int
    id_servidor: int
    id_dbms: int
    id_estado_instancia: int
    parametros_conexion: Optional[Dict[str, Any]] = None

class InstanciaCreate(InstanciaBase):
    pass

class InstanciaUpdate(BaseModel):
    nombre_instancia: Optional[str] = None
    puerto: Optional[int] = None
    id_servidor: Optional[int] = None
    id_dbms: Optional[int] = None
    id_estado_instancia: Optional[int] = None
    parametros_conexion: Optional[Dict[str, Any]] = None

class Instancia(InstanciaBase):
    id_instancia: int
    fecha_inicio: datetime
    model_config = ConfigDict(from_attributes=True)

# --- Base de Datos ---

class BaseDatosBase(BaseModel):
    nombre_base: str
    tamano_mb: Optional[Decimal] = None
    id_instancia: int
    id_estado_bd: int

class BaseDatosCreate(BaseDatosBase):
    pass

class BaseDatos(BaseDatosBase):
    id_base_datos: int
    fecha_creacion: datetime
    model_config = ConfigDict(from_attributes=True)

# --- Test de Conexión Dinámico ---

class ConnectionTestRequest(BaseModel):
    direccion_ip: str
    puerto: Optional[int] = None
    usuario: str
    password: str
    oracle_sid: Optional[str] = None

class BaseDatosSearchResult(BaseModel):
    id_base_datos: int
    nombre_base: str
    ip_servidor: str
    nombre_servidor: str
    tipo_dbms: str
    version_dbms: str
    estado_bd: str
    model_config = ConfigDict(from_attributes=True)

class DatabaseInfo(BaseModel):
    id_base_datos: Optional[int] = None
    nombre: Optional[str] = None
    tamano_mb: Optional[Decimal] = None
    estado: str

class GlobalAssetResponse(BaseModel):
    id_instancia: Optional[int] = None
    ip: str
    motor: str
    instancia: str
    servidor: str
    criticidad: str
    bases_de_datos: List[DatabaseInfo] = []
    model_config = ConfigDict(from_attributes=True)
