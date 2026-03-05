# ============================================================
# SERVIDOR DEL JUEGO DE GATO CON gRPC
# Este archivo contiene toda la logica del juego.
# El servidor se encarga de:
# - Recibir a los jugadores que se conectan
# - Controlar los turnos
# - Validar los movimientos
# - Detectar cuando alguien gana o hay empate
# - Notificar a los jugadores de lo que pasa (via streaming)
# ============================================================

import random       # Para elegir al azar quien empieza
import threading    # Para manejar varios jugadores al mismo tiempo
import time         # Para las pausas en el loop de streaming
import os           # Para leer variables de entorno (como el puerto en Render)
from concurrent import futures  # Para crear el pool de hilos del servidor gRPC
import grpc                     # La libreria principal de gRPC
import gato_pb2                 # Los mensajes definidos en gato.proto (generado automaticamente por el arhcivo proto)
import gato_pb2_grpc            # El servicio definido en gato.proto (generado automaticamente por el archivo proto)


class GatoServicer(gato_pb2_grpc.GatoServicer):
    """
    Clase principal del servidor. Hereda de GatoServicer que fue generado
    a partir del archivo gato.proto. Aqui se implementan todas las funciones
    remotas (RPCs) que el cliente puede llamar.
    """

    def __init__(self):
        # Candado para que cuando dos jugadores hagan algo al mismo tiempo, no se mezclen las operaciones y causen errores
        self.lock = threading.Lock()

        # El tablero es una lista de 9 posiciones (como una cuadricula de 3x3)
        # 0 = casilla vacia, 1 = jugador 1 (X), 2 = jugador 2 (O)
        # Las posiciones van asi:
        #  0 | 1 | 2
        # ---+---+---
        #  3 | 4 | 5
        # ---+---+---
        #  6 | 7 | 8
        self.tablero = [0] * 9

        # Turno actual (1 o 2, None si no ha empezado)
        self.turno = None

        # Diccionario que guarda los jugadores conectados: {id: nombre}
        self.jugadores = {}

        # Diccionario con las colas de eventos de cada jugador: {id: lista_de_eventos}
        # Cada jugador tiene su propia lista donde el servidor pone los eventos que le quiere mandar (como un buzon de mensajes)
        self.streams = {}

        # Conjunto de jugadores que dijeron "si" a jugar de nuevo
        self.jugadores_listos = set()

        # Contador para asignar el siguiente ID
        self.next_id = 1

    # ---Metodos auxiliares---

    def _enviar_evento(self, jugador_id, evento):
        """
        Pone un evento en la cola (buzon) de un jugador especifico.
        El jugador lo recibira en su stream cuando el loop lo envie.
        """
        # Solo envia si el jugador sigue conectado
        if jugador_id in self.streams:
            self.streams[jugador_id].append(evento)

    def _enviar_a_todos(self, evento):
        """
        Pone un evento en la cola de TODOS los jugadores conectados.
        Util para notificar cosas que les interesan a ambos.
        """
        for jid in self.streams:
            self.streams[jid].append(evento)

    def _iniciar_nueva_partida(self):
        """
        Prepara todo para una nueva partida:
        - Limpia el tablero (todas las casillas en 0)
        - Limpia la lista de jugadores listos
        - Elige al azar quien empieza
        - Notifica a ambos jugadores que la partida comenzo
        """
        # Reiniciar el tablero a todas las casillas vacias
        self.tablero = [0] * 9

        # Limpiar el conjunto de jugadores listos para reinicio
        self.jugadores_listos.clear()

        # Obtener la lista de ID de los jugadores conectados
        ids = list(self.jugadores.keys())

        # Elegir al azar cual de los dos empieza
        self.turno = random.choice(ids)
        print(f"Nueva partida. Turno inicial: Jugador {self.turno}")

        # Enviar un evento de INICIO a cada jugador
        for jid in self.jugadores:
            evento = gato_pb2.Evento(
                tipo=gato_pb2.Evento.INICIO,      # Tipo: la partida empezo
                jugador_id=jid,                     # A quien va dirigido
                turno=self.turno,                   # De quien es el turno
                tablero=self.tablero,               # El tablero limpio
                mensaje=f"Partida iniciada! Turno del Jugador {self.turno}"
            )
            self._enviar_evento(jid, evento)

    def _verificar_ganador(self):
        """
        Revisa si alguien ya gano o si hubo empate.
        Retorna:
          0 = la partida sigue, nadie ha ganado
          1 = gano el jugador 1
          2 = gano el jugador 2
          3 = empate (tablero lleno y nadie gano)
        """
        # Todas las combinaciones ganadoras (filas, columnas y diagonales)
        victorias = [
            [0, 1, 2], [3, 4, 5], [6, 7, 8],  # Filas horizontales
            [0, 3, 6], [1, 4, 7], [2, 5, 8],  # Columnas verticales
            [0, 4, 8], [2, 4, 6]              # Diagonales
        ]

        # Revisar cada combinacion ganadora
        for a, b, c in victorias:
            # Si las tres casillas tienen el mismo valor y no estan vacias
            if self.tablero[a] != 0 and self.tablero[a] == self.tablero[b] == self.tablero[c]:
                return self.tablero[a]  # Retorna 1 o 2 (quien gano)

        # Si no hay casillas vacias (0) en el tablero, es empate
        if 0 not in self.tablero:
            return 3  # Empate

        #la partida sigue
        return 0

    # --- Funciones remotas (RPCs) ----

    def UnirsePartida(self, request, context):
        """
        RPC con streaming del servidor al cliente.
        Cuando un cliente llama esta funcion:
        1. Se le asigna un ID (1 o 2)
        2. Se queda escuchando eventos en un loop infinito
        3. Cada vez que el servidor pone algo en su cola, se lo envia

        Aqui, el servidor pone eventos en una cola y el cliente los recibe por el stream.

        La palabra "yield" es la que envia cada evento al cliente.
        """

        # Bloquear para que no haya problemas si dos jugadores se conectan al mismo tiempo
        with self.lock:
            # Si ya hay 2 jugadores, no se puede unir
            if len(self.jugadores) >= 2:
                evento = gato_pb2.Evento(
                    tipo=gato_pb2.Evento.ESPERA,
                    mensaje="La partida esta llena."
                )
                yield evento  # Enviar este unico evento
                return        # Terminar la conexion

            # Asignar el ID disponible (1 o 2)
            if 1 not in self.jugadores:
                jugador_id = 1  # Si no hay jugador 1, asignar el 1
            else:
                jugador_id = 2  # Si ya hay jugador 1, asignar el 2

            # Registrar al jugador con su nombre
            self.jugadores[jugador_id] = request.nombre

            # Crear su cola de eventos (lista vacia donde se iran poniendo mensajes)
            self.streams[jugador_id] = []
            print(f"-> {request.nombre} unido como Jugador {jugador_id}")

            # Enviar la confirmacion de que se conecto
            self.streams[jugador_id].append(gato_pb2.Evento(
                tipo=gato_pb2.Evento.ESPERA,
                jugador_id=jugador_id,
                mensaje=f"Conectado como Jugador {jugador_id}. Esperando oponente..."
            ))

            # Si ya se conectaron los 2 jugadores, iniciar la partida
            if len(self.jugadores) == 2:
                self._iniciar_nueva_partida()

        # --- Loop principal de streaming ---
        # Este loop se queda corriendo mientras el cliente este conectado.
        # Cada 50 milisegundos revisa si hay eventos pendientes en la cola y si los hay, los envia al cliente con "yield".
        try:
            while context.is_active():  # Mientras la conexion este activa
                eventos_pendientes = []

                # Bloquear para revisar la cola de forma segura
                with self.lock:
                    # Si hay eventos en la cola del jugador
                    if jugador_id in self.streams and self.streams[jugador_id]:
                        # Copiar los eventos pendientes
                        eventos_pendientes = list(self.streams[jugador_id])
                        # Limpiar la cola (ya los vamos a enviar)
                        self.streams[jugador_id].clear()

                # Enviar cada evento pendiente al cliente
                for ev in eventos_pendientes:
                    yield ev  # "yield" envia el evento por el stream

                # Esperar 50ms para no saturar el procesador
                time.sleep(0.05)

        finally:
            # Cuando el cliente se desconecta (cierra la ventana, se cae la red, etc.) se ejecuta esta parte para limpiar sus datos
            with self.lock:
                if jugador_id in self.jugadores:
                    del self.jugadores[jugador_id]       # Quitar de la lista de jugadores
                if jugador_id in self.streams:
                    del self.streams[jugador_id]         # Quitar su cola de eventos
                if jugador_id in self.jugadores_listos:
                    self.jugadores_listos.remove(jugador_id)  # Quitar de listos
                print(f"Jugador {jugador_id} desconectado.")

    def Mover(self, request, context):
        """
        RPC que procesa un movimiento. El cliente envia quien juega y en que casilla.
        El servidor valida que sea su turno, que la casilla este vacia, etc.
        Si el movimiento es valido, actualiza el tablero y notifica a ambos jugadores.
        """
        with self.lock:
            jugador = request.jugador    # Quien quiere jugar (1 o 2)
            posicion = request.posicion  # En que casilla (0 al 8)

            # Validar que el movimiento sea correcto:
            # - Que sea el turno de ese jugador
            # - Que la posicion este dentro del rango (0 a 8)
            # - Que la casilla este vacia (valor 0)
            if (jugador != self.turno or
                posicion < 0 or posicion > 8 or
                self.tablero[posicion] != 0):
                # Si algo no esta bien, rechazar el movimiento
                return gato_pb2.MoverResponse(exito=False)

            # El movimiento es valido: colocar la ficha en el tablero
            self.tablero[posicion] = jugador

            # Revisar si con este movimiento alguien gano o hubo empate
            ganador = self._verificar_ganador()

            if ganador != 0:
                # La partida termino: notificar a ambos jugadores
                for jid in self.jugadores:
                    self._enviar_evento(jid, gato_pb2.Evento(
                        tipo=gato_pb2.Evento.FIN_PARTIDA,
                        jugador_id=jid,
                        ganador=ganador,
                        tablero=self.tablero,
                        mensaje="Empate!" if ganador == 3 else f"Gano el Jugador {ganador}!"
                    ))
            else:
                # La partida sigue: cambiar el turno al otro jugador
                # Si era turno del 1, ahora le toca al 2 y viceversa
                self.turno = 2 if self.turno == 1 else 1

                # Notificar a ambos jugadores del movimiento y el nuevo turno
                for jid in self.jugadores:
                    self._enviar_evento(jid, gato_pb2.Evento(
                        tipo=gato_pb2.Evento.MOVIMIENTO,
                        jugador_id=jugador,         # Quien hizo el movimiento
                        posicion=posicion,           # En que casilla
                        turno=self.turno,            # A quien le toca ahora
                        tablero=self.tablero,        # Como quedo el tablero
                        mensaje=f"Turno del Jugador {self.turno}"
                    ))

            # Responder al cliente que el movimiento fue exitoso
            return gato_pb2.MoverResponse(exito=True)

    def ObtenerTablero(self, request, context):
        """
        RPC que retorna el estado actual del tablero.
        Util para sincronizar clientes.
        """
        with self.lock:
            return gato_pb2.TableroResponse(casillas=self.tablero)

    def ConfirmarReinicio(self, request, context):
        """
        RPC que recibe la decision del jugador sobre si quiere jugar de nuevo.
        Si ambos dicen que si, se inicia una nueva partida.
        Si uno dice que no, se le notifica al otro que tiene que esperar.
        """
        with self.lock:
            jid = request.jugador_id  # Quien esta respondiendo

            if not request.quiere_jugar:
                # El jugador NO quiere jugar de nuevo
                if jid in self.jugadores:
                    del self.jugadores[jid]  # Quitarlo de la lista

                if jid in self.streams:
                    # Enviarle un ultimo mensaje antes de que se vaya
                    self.streams[jid].append(gato_pb2.Evento(
                        tipo=gato_pb2.Evento.ESPERA,
                        mensaje="Has salido de la partida."
                    ))

                # Avisar al otro jugador que su oponente se fue
                for other_id in self.jugadores:
                    self._enviar_evento(other_id, gato_pb2.Evento(
                        tipo=gato_pb2.Evento.ESPERA,
                        mensaje="El oponente se fue. Esperando nuevo jugador..."
                    ))
            else:
                # El jugador SI quiere jugar de nuevo
                self.jugadores_listos.add(jid)  # Agregarlo a la lista de listos

                if len(self.jugadores_listos) == 2:
                    # Si los dos ya dijeron que si, iniciar nueva partida
                    self._iniciar_nueva_partida()
                else:
                    # Solo uno ha dicho que si, avisarle que espere al otro
                    self._enviar_evento(jid, gato_pb2.Evento(
                        tipo=gato_pb2.Evento.ESPERA,
                        mensaje="Esperando al otro jugador..."
                    ))

        # Retornar un mensaje vacio 
        return gato_pb2.Vacio()

    def SalirJugador(self, request, context):
        """
        RPC que se llama cuando un jugador decide salir de la partida.
        Limpia sus datos del servidor.
        """
        with self.lock:
            jid = request.jugador_id

            # Quitar al jugador de todas las listas
            if jid in self.jugadores:
                del self.jugadores[jid]
            if jid in self.jugadores_listos:
                self.jugadores_listos.remove(jid)

            print(f"Jugador {jid} fuera.")

        return gato_pb2.Vacio()


# ============================================================
# FUNCION PRINCIPAL: arranca el servidor gRPC
# ============================================================
def serve():
    # Crear el servidor gRPC con un pool de hasta 10 hilos
    # (permite atender a varios clientes al mismo tiempo)
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))

    # Registrar nuestro servicio (GatoServicer) en el servidor
    gato_pb2_grpc.add_GatoServicer_to_server(GatoServicer(), server)

    # Leer el puerto de la variable de entorno PORT (Render la asigna automaticamente)
    # Si no existe (por ejemplo corriendo en local), usa 50051 por defecto
    port = os.environ.get("PORT", "50051")

    # Configurar en que direccion y puerto va a escuchar
    # 0.0.0.0 significa "todas las interfaces de red" (acepta conexiones de cualquier IP)
    server.add_insecure_port(f"0.0.0.0:{port}")

    # Arrancar el servidor
    server.start()
    print(f"Servidor gRPC listo en puerto {port}...")

    try:
        # Mantener el servidor corriendo hasta que se cierre con Ctrl+C
        server.wait_for_termination()
    except KeyboardInterrupt:
        print("\nServidor detenido.")
        server.stop(0)  # Detener el servidor de forma limpia


# Si este archivo se ejecuta directamente (python Server.py), arranca el servidor
if __name__ == "__main__":
    serve()
