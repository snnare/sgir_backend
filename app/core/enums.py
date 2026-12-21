"""Centralized IntEnum constants aligned with SGIR/bd/init/02_seed.sql."""

from enum import IntEnum


class EstadoGeneral(IntEnum):
    ACTIVO = 1
    INACTIVO = 2
    PENDIENTE = 3
    EXITO = 4
    FALLO = 5
    ABIERTA = 6
    CERRADA = 7
    EN_PROGRESO = 8
    EXPIRADO = 9


class RolUsuario(IntEnum):
    ADMIN = 1
    OPERADOR = 2
    AUDITOR = 3


class TipoAcceso(IntEnum):
    SSH = 1
    DB_NATIVE = 2
    SFTP = 3


class NivelAlerta(IntEnum):
    INFORMATIVO = 1
    ADVERTENCIA = 2
    CRITICO = 3
    FATAL = 4


class DBMSId(IntEnum):
    POSTGRESQL = 1
    MYSQL5 = 2
    MYSQL8 = 3
    ORACLE = 4
    MONGODB = 5


class TipoEventoAuditoria(IntEnum):
    INICIO_SESION = 1
    CIERRE_SESION = 2
    FALLA_AUTENTICACION = 3
    CREACION_USUARIO = 4
    MODIFICACION_CONFIGURACION = 5
    EJECUCION_RESPALDO = 6
    RESTAURACION_DATOS = 7
