import threading
import time
import random
from pymodbus.server import StartTcpServer
from pymodbus.device import ModbusDeviceIdentification
from pymodbus.datastore import ModbusSequentialDataBlock, ModbusSlaveContext, ModbusServerContext

# --- CONFIGURACIÓN ---
PORT = 5020
# Direcciones Modbus (ajustadas a índice 0)
ADDR_LEVEL = 3000      # HR 3001
ADDR_PRESSURE = 3009   # HR 3010
ADDR_SPEED = 40119     # HR 40120
ADDR_PUMP_STATUS = 16  # Coil 17 (0-indexed)

# Valores Iniciales (escalados x10 para manejar 1 decimal)
INITIAL_LEVEL = 450    # 45.0
INITIAL_PRESSURE = 25  # 2.5
INITIAL_SPEED = 350    # 35.0
INITIAL_STATUS = True  # 1 = Encendida

def simulation_worker(context):
    """
    Hilo encargado de simular la dinámica de la planta.
    """
    print("[Simulador] Hilo de simulación iniciado...", flush=True)
    last_speed = INITIAL_SPEED
    
    # Obtenemos el slave context (unidad 0 por defecto)
    slave_id = 0x00
    store = context[slave_id]

    while True:
        try:
            # 1. Leer valores actuales del servidor
            # Holding Registers (fc=3) y Coils (fc=1)
            current_status = store.getValues(1, ADDR_PUMP_STATUS, count=1)[0]
            current_speed = store.getValues(3, ADDR_SPEED, count=1)[0]
            
            # Detectar cambio en la consigna de velocidad (HR 40120)
            if current_speed != last_speed:
                print(f"[Evento] Cambio de Consigna Velocidad: {last_speed/10:.1f} Hz -> {current_speed/10:.1f} Hz", flush=True)
                last_speed = current_speed

            # 2. Simular Dinámica de Presión
            # La presión depende de si la bomba está encendida y de la velocidad
            if current_status:
                # Presión proporcional a la velocidad con un poco de ruido
                # Velocidad 0-500 (0-50.0 Hz) -> Presión 0-100 (0.0-10.0 bar), escalado x10
                target_pressure = (current_speed / 500.0) * 100
                noise = random.uniform(-2, 2)
                new_pressure = int(target_pressure + noise)
            else:
                new_pressure = 0 # Bomba apagada

            # 3. Simular Dinámica de Nivel
            # El nivel baja si la bomba está encendida y sube lentamente (entrada)
            current_level = store.getValues(3, ADDR_LEVEL, count=1)[0]
            if current_status:
                # Baja nivel basado en velocidad
                flow_rate = (current_speed / 500.0) * 2 
                new_level = current_level - flow_rate
            else:
                # Sube nivel por entrada constante
                new_level = current_level + 0.5
            
            # Limites de nivel 0-100
            new_level = max(0, min(1000, new_level))

            # 4. Escribir valores actualizados en el servidor
            store.setValues(3, ADDR_PRESSURE, [int(new_pressure)])
            store.setValues(3, ADDR_LEVEL, [int(new_level)])

        except Exception as e:
            print(f"[Error Simulación] {e}", flush=True)

        time.sleep(1)

def run_server():
    # Definición de bloques de datos
    # Usamos ModbusSequentialDataBlock para inicializar rangos de registros
    # Para simplificar, creamos un bloque grande que cubra hasta la dirección 40120
    # Nota: Pymodbus 3.x maneja los bloques de forma eficiente.
    
    # Inicializamos los valores específicos
    # HRs: 3001=450, 3010=25, 40120=350
    # Para hacer esto eficientemente, podemos pre-llenar un bloque o setearlos después.
    # Aquí creamos el contexto y luego seteamos los valores iniciales.
    
    store = ModbusSlaveContext(
        di=ModbusSequentialDataBlock(0, [0]*100),
        co=ModbusSequentialDataBlock(0, [0]*100),
        hr=ModbusSequentialDataBlock(0, [0]*40121), # Suficiente para llegar a 40120
        ir=ModbusSequentialDataBlock(0, [0]*100)
    )
    
    # Setear valores iniciales
    store.setValues(3, ADDR_LEVEL, [INITIAL_LEVEL])
    store.setValues(3, ADDR_PRESSURE, [INITIAL_PRESSURE])
    store.setValues(3, ADDR_SPEED, [INITIAL_SPEED])
    store.setValues(1, ADDR_PUMP_STATUS, [INITIAL_STATUS]) # Coils es función 1

    context = ModbusServerContext(slaves=store, single=True)
    
    # Identificación del servidor
    identity = ModbusDeviceIdentification()
    identity.VendorName = 'GDA-OT'
    identity.ProductCode = 'Sim-L0'
    identity.ProductName = 'Planta Simulator'
    identity.ModelName = 'Prototype-V1'
    identity.MajorMinorRevision = '1.0'

    # Iniciar hilo de simulación
    sim_thread = threading.Thread(target=simulation_worker, args=(context,), daemon=True)
    sim_thread.start()

    print(f"Iniciando Servidor Modbus TCP en el puerto {PORT}...", flush=True)
    StartTcpServer(context=context, identity=identity, address=("0.0.0.0", PORT))

if __name__ == "__main__":
    run_server()
