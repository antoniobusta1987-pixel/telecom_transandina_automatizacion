"""
Módulo de auditoría y respaldo de configuración de red vía SSH (Netmiko).

Permite conectarse de forma segura a dispositivos de red, extraer la
running-config, almacenar un respaldo local con marca de tiempo y registrar
cada evento de auditoría utilizando el módulo nativo logging.
"""

from datetime import datetime
import logging
import os
from pathlib import Path
from unittest.mock import MagicMock

# Si ejecutas en Google Colab por primera vez, descomenta la siguiente línea:
# !pip install netmiko

from netmiko import ConnectHandler
from netmiko.exceptions import (
    NetmikoAuthenticationException,
    NetmikoTimeoutException,
)

# Configuración del registro de auditoría estructurado
LOG_FILE = "auditoria_respaldos_red.log"
BACKUP_DIR = Path("respaldos_config")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
    force=True,  # Asegura que el logging funcione correctamente dentro de Jupyter/Colab
)


def obtener_inventario_dispositivos() -> list[dict]:
    """Retorna el inventario de nodos a auditar usando credenciales de entorno."""
    usuario_ssh = os.getenv("NET_SSH_USER", "operador_auditor")
    clave_ssh = os.getenv("NET_SSH_PASS", "ClaveTemporal2026!")
    clave_enable = os.getenv("NET_ENABLE_SECRET", "EnableTemporal2026!")

    # Ejemplo de inventario (ajustar IPs y device_type según topología de prueba)
    return [
        {
            "hostname": "RTR-NORTE-01",
            "device_type": "cisco_ios",
            "host": os.getenv("TARGET_HOST", "192.168.10.1"),
            "username": usuario_ssh,
            "password": clave_ssh,
            "secret": clave_enable,
            "timeout": 15,
            "modo_simulacion": True,  # Cambiar a False en red real con equipos físicos
            "simular_timeout": False,
        },
        {
            "hostname": "RTR-MINERIA-02",
            "device_type": "cisco_ios",
            "host": "192.168.20.1",
            "username": usuario_ssh,
            "password": clave_ssh,
            "secret": clave_enable,
            "timeout": 15,
            "modo_simulacion": True,
            "simular_timeout": True,  # Simula caída de enlace para probar try/except
        },
    ]


def _crear_sesion_simulada(hostname: str, ip_host: str, simular_timeout: bool):
    """Simula una sesión Netmiko para pruebas en entornos sin hardware físico (Colab)."""
    if simular_timeout:
        raise NetmikoTimeoutException(
            f"Tiempo de espera agotado (timeout) al conectar con {ip_host}"
        )

    sesion_mock = MagicMock()
    sesion_mock.__enter__.return_value = sesion_mock
    sesion_mock.__exit__.return_value = False
    sesion_mock.send_command.return_value = (
        f"!\nhostname {hostname}\n!\nservice password-encryption\n!\n"
        f"interface GigabitEthernet0/0\n ip address {ip_host} 255.255.255.0\n no shutdown\n!\n"
        "line vty 0 4\n transport input ssh\n exec-timeout 5 0\n!\nend\n"
    )
    return sesion_mock


def respaldar_running_config(dispositivo: dict, carpeta_respaldo: Path) -> bool:
    """
    Conecta vía SSH a un dispositivo, extrae la running-config y la guarda.

    Args:
        dispositivo: Diccionario con parámetros de conexión Netmiko.
        carpeta_respaldo: Ruta donde se almacenarán los archivos de respaldo.

    Returns:
        True si el respaldo se completó correctamente, False en caso de error.
    """
    # Se copia el diccionario y se extraen claves propias que Netmiko no acepta
    parametros_conexion = dispositivo.copy()
    ip_host = parametros_conexion.get("host", "0.0.0.0")
    hostname = parametros_conexion.pop("hostname", ip_host)
    modo_simulacion = parametros_conexion.pop("modo_simulacion", False)
    simular_timeout = parametros_conexion.pop("simular_timeout", False)

    try:
        logging.info(f"Iniciando sesión SSH hacia {hostname} ({ip_host}).")

        gestor_conexion = (
            _crear_sesion_simulada(hostname, ip_host, simular_timeout)
            if modo_simulacion
            else ConnectHandler(**parametros_conexion)
        )

        with gestor_conexion as conexion:
            if parametros_conexion.get("secret"):
                conexion.enable()

            running_config = conexion.send_command("show running-config")

            if not running_config or not running_config.strip():
                logging.warning(
                    f"La salida de 'show running-config' en {hostname} ({ip_host}) llegó vacía."
                )
                return False

            carpeta_respaldo.mkdir(parents=True, exist_ok=True)
            marca_tiempo = datetime.now().strftime("%Y%m%d_%H%M%S")
            archivo_destino = carpeta_respaldo / f"{hostname}_{marca_tiempo}.cfg"

            archivo_destino.write_text(running_config, encoding="utf-8")
            logging.info(
                f"Respaldo completado en '{archivo_destino}' y sesión SSH cerrada."
            )
            return True

    except NetmikoTimeoutException as err_timeout:
        logging.error(
            f"Fallo de conexión (Timeout) con {hostname} ({ip_host}): {err_timeout}"
        )
        return False

    except NetmikoAuthenticationException as err_auth:
        logging.error(
            f"Fallo de autenticación SSH en {hostname} ({ip_host}): {err_auth}"
        )
        return False

    except Exception as err_general:
        logging.error(
            f"Error inesperado al auditar {hostname} ({ip_host}): {err_general}"
        )
        return False


def main() -> None:
    """Ejecuta el proceso completo de auditoría y respaldo sobre el inventario."""
    logging.info("=== INICIO DE AUDITORÍA Y RESPALDO DE CONFIGURACIÓN ===")
    inventario = obtener_inventario_dispositivos()
    exitosos = 0

    for equipo in inventario:
        if respaldar_running_config(equipo, BACKUP_DIR):
            exitosos += 1

    logging.info(
        f"=== PROCESO FINALIZADO: {exitosos}/{len(inventario)} respaldos exitosos ==="
    )


if __name__ == "__main__":
    main()
