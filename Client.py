# ============================================================
# CLIENTE DE CONSOLA PARA EL JUEGO DE GATO CON gRPC
# Este es el cliente que funciona en la terminal (sin ventana).
# Se conecta al servidor, escucha los eventos por streaming y permite al jugador hacer movimientos escribiendo numeros.
# ============================================================

import sys          
import threading    
import grpc         # La libreria principal de gRPC
import gato_pb2     # Los mensajes definidos en gato.proto (generado automaticamente)
import gato_pb2_grpc  # El servicio definido en gato.proto (generado automaticamente)


def dibujar_tablero(t):
    """
    Dibuja el tablero en la consola de forma visual.
    Recibe una lista de 9 numeros y los convierte en X, O o espacio.
    Ejemplo de como se ve:
      X | O | X
     ---+---+---
        | X | O
     ---+---+---
      O |   | X
    """
    # Diccionario que convierte los numeros a simbolos
    # 0 = espacio (casilla vacia), 1 = X, 2 = O
    s = {0: " ", 1: "X", 2: "O"}

    # Imprimir las 3 filas del tablero con separadores
    print(f"\n {s[t[0]]} | {s[t[1]]} | {s[t[2]]}")
    print("---+---+---")
    print(f" {s[t[3]]} | {s[t[4]]} | {s[t[5]]}")
    print("---+---+---")
    print(f" {s[t[6]]} | {s[t[7]]} | {s[t[8]]}\n")


def hacer_movimiento(stub, mi_id):
    """
    Pide al jugador que ingrese una posicion (0-8) y envia el movimiento al servidor.
    Si el movimiento no es valido, vuelve a pedir otra posicion.

    Parametros:
    - stub: el objeto que permite llamar funciones del servidor
    - mi_id: el numero del jugador (1 o 2)
    """
    while True:
        try:
            # Pedir al jugador que escriba un numero del 0 al 8
            p = int(input("Tu turno (0-8): "))

            # Enviar el movimiento al servidor usando la funcion remota Mover
            resp = stub.Mover(gato_pb2.MoverRequest(jugador=mi_id, posicion=p))

            if resp.exito:
                break  # El movimiento fue aceptado, salir del loop
            else:
                print("Movimiento invalido, intenta otra casilla.")

        except ValueError:
            # Si el jugador escribio algo que no es un numero
            print("Entrada no valida, ingresa un numero del 0 al 8.")

        except Exception as e:
            # Si hubo un error de conexion u otro problema
            print(f"Error: {e}")
            break


def main():
    """
    Funcion principal del cliente de consola.
    1. Pide la direccion del servidor y el nombre del jugador
    2. Se conecta al servidor
    3. Se une a la partida y escucha eventos en un loop
    4. Segun el tipo de evento, muestra informacion o pide movimientos
    """

    # Pedir la direccion del servidor (si no escribe nada, usa localhost:50051)
    host = input("Servidor (default: localhost:50051): ").strip()
    if not host:
        host = "localhost:50051"

    # Pedir el nombre del jugador
    nombre = input("Tu nombre: ").strip()
    if not nombre:
        nombre = "Jugador"

    # Crear el canal de comunicacion con el servidor (sin cifrado/SSL)
    channel = grpc.insecure_channel(host)

    # Crear el "stub" que es el objeto que nos permite llamar las funciones remotas del servidor como si fueran funciones locales
    stub = gato_pb2_grpc.GatoStub(channel)

    # Variables de estado del cliente
    mi_id = 0                  # El ID que me asigne el servidor (1 o 2)
    partida_terminada = False  # Si la partida ya termino o no

    print(f"Conectando como '{nombre}'...")

    try:
        # Llamar a UnirsePartida en el servidor
        # Esto retorna un "stream" (flujo continuo) de eventos
        # El "for" se queda escuchando hasta que el stream se cierre
        stream = stub.UnirsePartida(gato_pb2.NombreRequest(nombre=nombre))

        # Recorrer cada evento que llega del servidor
        for evento in stream:

            # --- EVENTO DE ESPERA ---
            # El servidor nos dice que esperemos (al oponente, al reinicio, etc.)
            if evento.tipo == gato_pb2.Evento.ESPERA:
                if evento.jugador_id > 0:
                    mi_id = evento.jugador_id  # Guardar nuestro ID
                print(f"\n[INFO] {evento.mensaje}")

            # --- EVENTO DE INICIO ---
            # La partida acaba de empezar
            elif evento.tipo == gato_pb2.Evento.INICIO:
                mi_id = evento.jugador_id       # Guardar/actualizar nuestro ID
                partida_terminada = False         # La partida esta en curso
                simbolo = "X" if mi_id == 1 else "O"  # Jugador 1 es X, jugador 2 es O

                # Mostrar informacion de la partida
                print(f"\n{'='*35}")
                print(f"  Partida Iniciada!")
                print(f"  Eres Jugador {mi_id} ({simbolo})")
                print(f"{'='*35}")

                # Si es nuestro turno, pedir movimiento
                if mi_id == evento.turno:
                    hacer_movimiento(stub, mi_id)
                else:
                    print("Espera el turno del oponente...")

            # --- EVENTO DE MOVIMIENTO ---
            # Alguien hizo un movimiento (puede ser propio o del oponente)
            elif evento.tipo == gato_pb2.Evento.MOVIMIENTO:
                # Mostrar como quedo el tablero
                dibujar_tablero(list(evento.tablero))

                # Si ahora es nuestro turno, pedir movimiento
                if mi_id == evento.turno:
                    hacer_movimiento(stub, mi_id)
                else:
                    print(f"Turno del Jugador {evento.turno}...")

            # --- EVENTO DE FIN DE PARTIDA ---
            # La partida termino (alguien gano o fue empate)
            elif evento.tipo == gato_pb2.Evento.FIN_PARTIDA:
                partida_terminada = True

                # Mostrar el tablero final
                dibujar_tablero(list(evento.tablero))

                # Mostrar el resultado
                if evento.ganador == 3:
                    print("Es un EMPATE!")
                elif evento.ganador == mi_id:
                    print("GANASTE!")
                else:
                    print("Perdiste...")

                # Preguntar si quiere jugar otra vez
                op = input("\nQuieres jugar otra vez? (s/n): ")
                quiere = op.lower() == 's'

                # Enviar la decision al servidor
                stub.ConfirmarReinicio(gato_pb2.ReinicioRequest(
                    jugador_id=mi_id,
                    quiere_jugar=quiere
                ))

                # Si no quiere jugar, salir del loop
                if not quiere:
                    print("Saliendo...")
                    break

    except grpc.RpcError as e:
        # Error de conexion con el servidor
        print(f"Error de conexion: {e.details()}")

    except KeyboardInterrupt:
        # El jugador presiono Ctrl+C para salir
        print("\nDesconectado.")

    finally:
        # Siempre cerrar el canal al terminar
        channel.close()


# Si este archivo se ejecuta directamente (python Client.py), arranca el cliente
if __name__ == "__main__":
    main()
