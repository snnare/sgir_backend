from datetime import datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict

# --- Catálogos ---

class TipoMetricaBase(BaseModel):
    nombre_tipo: str
    unidad_medida: str

class TipoMetricaCreate(TipoMetricaBase):
    pass

class TipoMetricaResponse(TipoMetricaBase):
    id_tipo_metrica: int
    model_config = ConfigDict(from_attributes=True)

class NivelAlertaBase(BaseModel):
    nombre_nivel: str

class NivelAlertaCreate(NivelAlertaBase):
    pass

class NivelAlertaResponse(NivelAlertaBase):
    id_nivel_alerta: int
    model_config = ConfigDict(from_attributes=True)

# --- Métricas Históricas ---

class MetricaBase(BaseModel):
    valor: Decimal
    id_monitoreo: int
    id_tipo_metrica: int

class MetricaCreate(MetricaBase):
    pass

class MetricaResponse(MetricaBase):
    id_metrica: int
    fecha_registro: datetime
    model_config = ConfigDict(from_attributes=True)

# --- Sesión de Monitoreo ---

class MonitoreoBase(BaseModel):
    id_servidor: int
    id_estado_monitoreo: int

class MonitoreoCreate(MonitoreoBase):
    pass

class MonitoreoResponse(MonitoreoBase):
    id_monitoreo: int
    fecha_inicio: datetime
    fecha_fin: Optional[datetime] = None
    metricas: List[MetricaResponse] = []
    model_config = ConfigDict(from_attributes=True)

# --- Métricas Específicas por Motor ---

class MySQL5Metrics(BaseModel):
    status: str
    uptime: int
    threads_connected: int
    threads_running: int
    max_connections: int
    questions: int
    queries_per_second: float
    slow_queries: int
    table_locks_waited: int
    innodb_row_lock_waits: int
    connection_usage_percent: float

class MySQL8Metrics(MySQL5Metrics):
    # MySQL 8 hereda la base de MySQL 5 pero podemos extenderla si es necesario
    pass

class MongoDBMetrics(BaseModel):
    status: str
    uptime: int
    connections_current: int
    connections_available: int
    connections_total_created: int
    op_inserts: int
    op_queries: int
    op_updates: int
    op_deletes: int
    mem_resident_mb: int
    mem_virtual_mb: int
    ok: float

# --- Alertas ---

class AlertaBase(BaseModel):
    descripcion: str
    id_servidor: int
    id_monitoreo: Optional[int] = None
    id_nivel_alerta: int
    id_estado_alerta: int

class AlertaCreate(AlertaBase):
    pass

class AlertaResponse(AlertaBase):
    id_alerta: int
    fecha_alerta: datetime
    model_config = ConfigDict(from_attributes=True)

# --- Oracle Modular Metrics (A, B, C) ---

class ConnectivityMetrics(BaseModel):
    status: str
    active_connections: int
    max_connections: int
    total_databases: int

class ResourceMetrics(BaseModel):
    threads_count: int
    memory_usage_mb: Decimal
    memory_max_mb: Decimal
    active_locks: int

class PerformanceMetrics(BaseModel):
    slow_queries_count: int
    avg_response_time_ms: Decimal
    cpu_usage_percent: Decimal

class OracleMonitoringResponse(BaseModel):
    id_instancia: int
    id_servidor: int
    nivel_criticidad: str
    timestamp: datetime
    grupo_a: ConnectivityMetrics
    grupo_b: Optional[ResourceMetrics] = None
    grupo_c: Optional[PerformanceMetrics] = None

# --- MySQL Modular Metrics (A, B, C) ---

class MySQLConnectivityMetrics(BaseModel):
    status: str
    uptime: int
    threads_connected: int
    max_connections: int
    connection_usage_percent: float

class MySQLResourceMetrics(BaseModel):
    threads_running: int
    questions: int
    queries_per_second: float
    slow_queries: int
    table_locks_waited: int

class MySQLPerformanceMetrics(BaseModel):
    innodb_row_lock_waits: int
    innodb_row_lock_time_avg: int
    innodb_buffer_pool_pages_dirty: int
    innodb_buffer_pool_read_requests: int
    innodb_buffer_pool_reads: int
    innodb_buffer_pool_hit_ratio: float

class MySQLModularMonitoringResponse(BaseModel):
    id_instancia: int
    id_servidor: int
    nivel_criticidad: str
    timestamp: datetime
    grupo_a: MySQLConnectivityMetrics
    grupo_b: Optional[MySQLResourceMetrics] = None
    grupo_c: Optional[MySQLPerformanceMetrics] = None


# --- MongoDB Modular Metrics (A, B, C) ---

class MongoConnectivityMetrics(BaseModel):
    status: str
    uptime: int
    ok: float

class MongoResourceMetrics(BaseModel):
    connections_current: int
    connections_available: int
    connections_total_created: int
    mem_resident_mb: int
    mem_virtual_mb: int

class MongoPerformanceMetrics(BaseModel):
    op_inserts: int
    op_queries: int
    op_updates: int
    op_deletes: int

class MongoModularMonitoringResponse(BaseModel):
    id_instancia: int
    id_servidor: int
    nivel_criticidad: str
    timestamp: datetime
    grupo_a: MongoConnectivityMetrics
    grupo_b: Optional[MongoResourceMetrics] = None
    grupo_c: Optional[MongoPerformanceMetrics] = None

