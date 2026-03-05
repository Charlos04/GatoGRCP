# ============================================================
# CLIENTE CON INTERFAZ GRAFICA PARA EL JUEGO DE GATO CON gRPC
# Este archivo crea una ventana con un tablero visual de 3x3,
# botones para conectar/desconectar, y campos para configurar
# el servidor. Usa Tkinter para la interfaz y gRPC para la
# comunicacion con el servidor.
# ============================================================

import sys          
import threading    # Para ejecutar la conexion en un hilo separado sin congelar la ventana
import grpc         # La libreria principal de gRPC
import gato_pb2     # Los mensajes definidos en gato.proto (generado automaticamente)
import gato_pb2_grpc  # El servicio definido en gato.proto (generado automaticamente)
import tkinter as tk              # Libreria para crear interfaces graficas
from tkinter import messagebox, font  # Para ventanas de dialogo y fuentes


class GatoGUI(tk.Tk):
    """
    Clase principal de la interfaz grafica. Hereda de tk.Tk que es la ventana principal.
    Maneja toda la interfaz visual y la comunicacion con el servidor gRPC.
    """

    # --- Colores del tema visual ---
    # Se definen como constantes de clase para poder cambiarlos facilmente
    BG_PRINCIPAL = "#1a1a2e"       # Fondo principal 
    BG_TABLERO = "#16213e"         # Fondo del tablero 
    COLOR_X = "#e94560"            # Color de la X 
    COLOR_O = "#4fc3f7"            # Color de la O 
    COLOR_VACIO = "#0f3460"        # Color de las casillas vacias 
    COLOR_TEXTO = "#eaeaea"        # Color del texto general 
    COLOR_BOTON = "#e94560"        # Color del boton conectar 
    COLOR_BOTON_HOVER = "#c81e45"  # Color del boton cuando pasas el mouse
    COLOR_CELDA_HOVER = "#1f2b47"  # Color de la celda cuando pasas el mouse
    COLOR_GANADOR = "#f5c518"      # Color para resaltar las casillas ganadoras
    COLOR_EMPATE = "#aaaaaa"       # Color para el empate

    def __init__(self):
        """
        Constructor: se ejecuta cuando se crea la ventana.
        Configura el tamano, el titulo, las variables de estado
        y construye todos los elementos visuales.
        """
        # Llamar al constructor de la clase padre (tk.Tk) para crear la ventana
        super().__init__()

        # Configurar propiedades de la ventana
        self.title("Gato - gRPC")               # Titulo de la ventana
        self.configure(bg=self.BG_PRINCIPAL)      # Color de fondo
        self.resizable(False, False)              # No permitir cambiar el tamaño
        self.geometry("520x680")                  # Tamaño de la ventana en pixeles

        # --- Variables de estado del juego ---
        self.stub = None              # Objeto para llamar funciones del servidor
        self.channel = None           # Canal de comunicacion con el servidor
        self.mi_id = 0                # Mi numero de jugador (1 o 2)
        self.mi_turno = False         # Si es mi turno o no
        self.partida_terminada = False  # Si la partida ya terminó
        self.conectado = False        # Si estoy conectado al servidor
        self.tablero_estado = [0] * 9  # Estado actual del tablero (copia local)
        self.stream_thread = None     # El hilo que escucha eventos del servidor

        # --- Fuentes para los textos ---
        self.fuente_titulo = font.Font(family="Segoe UI", size=22, weight="bold")
        self.fuente_celda = font.Font(family="Segoe UI", size=36, weight="bold")
        self.fuente_estado = font.Font(family="Segoe UI", size=13)
        self.fuente_boton = font.Font(family="Segoe UI", size=12, weight="bold")
        self.fuente_entrada = font.Font(family="Segoe UI", size=12)

        # Construir todos los elementos de la interfaz
        self._construir_interfaz()

        # Configurar que pasa cuando se cierra la ventana con la X
        self.protocol("WM_DELETE_WINDOW", self._al_cerrar)

    # ─── Construccion de la interfaz ──────────────────────────

    def _construir_interfaz(self):
        """
        Crea todos los elementos visuales de la ventana:
        - Titulo del juego
        - Campos de nombre, servidor y puerto
        - Boton de conectar
        - Label de estado (muestra mensajes al jugador)
        - Tablero de 3x3 con botones
        - Boton de salir
        """

        # --- Titulo ---
        tk.Label(
            self, text="GATO", font=self.fuente_titulo,
            bg=self.BG_PRINCIPAL, fg=self.COLOR_X
        ).pack(pady=(18, 2))

        # Subtitulo
        tk.Label(
            self, text="gRPC - Streaming Edition", font=("Segoe UI", 10),
            bg=self.BG_PRINCIPAL, fg="#666"
        ).pack(pady=(0, 10))

        # --- Panel de conexion (nombre y boton) ---
        frame_conn = tk.Frame(self, bg=self.BG_PRINCIPAL)  # Contenedor
        frame_conn.pack(pady=5)

        # Etiqueta "Nombre:"
        tk.Label(
            frame_conn, text="Nombre:", font=self.fuente_entrada,
            bg=self.BG_PRINCIPAL, fg=self.COLOR_TEXTO
        ).grid(row=0, column=0, padx=(0, 8))

        # Campo de texto para escribir el nombre
        self.entry_nombre = tk.Entry(
            frame_conn, font=self.fuente_entrada, width=16,
            bg="#0f3460", fg="white", insertbackground="white",
            relief="flat", bd=0, highlightthickness=2,
            highlightcolor=self.COLOR_X, highlightbackground="#0f3460"
        )
        self.entry_nombre.grid(row=0, column=1, padx=(0, 8), ipady=4)
        self.entry_nombre.insert(0, "Jugador")  # Texto por defecto

        # Boton "Conectar"
        self.btn_conectar = tk.Button(
            frame_conn, text="Conectar", font=self.fuente_boton,
            bg=self.COLOR_BOTON, fg="white", activebackground=self.COLOR_BOTON_HOVER,
            activeforeground="white", relief="flat", cursor="hand2",
            command=self._conectar, padx=16, pady=4  # Al hacer clic llama a _conectar
        )
        self.btn_conectar.grid(row=0, column=2)

        # --- Panel de servidor y puerto ---
        frame_ip = tk.Frame(self, bg=self.BG_PRINCIPAL)
        frame_ip.pack(pady=(5, 0))

        # Etiqueta "Servidor:"
        tk.Label(
            frame_ip, text="Servidor:", font=("Segoe UI", 10),
            bg=self.BG_PRINCIPAL, fg="#888"
        ).grid(row=0, column=0, padx=(0, 4))

        # Campo para la direccion del servidor
        self.entry_host = tk.Entry(
            frame_ip, font=("Segoe UI", 10), width=14,
            bg="#0f3460", fg="white", insertbackground="white",
            relief="flat", bd=0, highlightthickness=1,
            highlightcolor=self.COLOR_X, highlightbackground="#0f3460"
        )
        self.entry_host.grid(row=0, column=1, ipady=2, padx=(0, 6))
        self.entry_host.insert(0, "localhost")  # Valor por defecto

        # Etiqueta "Puerto:"
        tk.Label(
            frame_ip, text="Puerto:", font=("Segoe UI", 10),
            bg=self.BG_PRINCIPAL, fg="#888"
        ).grid(row=0, column=2, padx=(0, 4))

        # Campo para el puerto
        self.entry_puerto = tk.Entry(
            frame_ip, font=("Segoe UI", 10), width=6,
            bg="#0f3460", fg="white", insertbackground="white",
            relief="flat", bd=0, highlightthickness=1,
            highlightcolor=self.COLOR_X, highlightbackground="#0f3460"
        )
        self.entry_puerto.grid(row=0, column=3, ipady=2)
        self.entry_puerto.insert(0, "50051")  # Puerto por defecto de gRPC

        # --- Label de estado ---
        # Muestra mensajes como "Es tu turno", "Esperando oponente", etc.
        self.lbl_estado = tk.Label(
            self, text="Ingresa tu nombre y conectate al servidor",
            font=self.fuente_estado, bg=self.BG_PRINCIPAL, fg=self.COLOR_TEXTO
        )
        self.lbl_estado.pack(pady=(12, 6))

        # --- Label del jugador ---
        # Muestra "Jugador 1 (X)" o "Jugador 2 (O)" una vez conectado
        self.lbl_jugador = tk.Label(
            self, text="", font=("Segoe UI", 11, "bold"),
            bg=self.BG_PRINCIPAL, fg=self.COLOR_TEXTO
        )
        self.lbl_jugador.pack(pady=(0, 6))

        # --- Tablero 3x3 ---
        frame_tablero = tk.Frame(self, bg=self.BG_TABLERO, padx=6, pady=6)
        frame_tablero.pack(pady=8)

        # Crear los 9 botones del tablero
        self.botones = []
        for i in range(9):
            fila = i // 3   # Fila: 0,0,0,1,1,1,2,2,2
            col = i % 3     # Columna: 0,1,2,0,1,2,0,1,2

            btn = tk.Button(
                frame_tablero, text="", font=self.fuente_celda,
                width=4, height=1, bg=self.COLOR_VACIO, fg="white",
                activebackground=self.COLOR_CELDA_HOVER, activeforeground="white",
                relief="flat", bd=0, cursor="hand2",
                # lambda crea una funcion que recuerda la posicion de cada boton
                command=lambda pos=i: self._hacer_movimiento(pos)
            )
            btn.grid(row=fila, column=col, padx=3, pady=3)
            btn.config(state="disabled")  # Deshabilitado hasta que empiece la partida
            self.botones.append(btn)

        # --- Boton de salir ---
        self.btn_salir = tk.Button(
            self, text="Salir de la partida", font=("Segoe UI", 10),
            bg="#333", fg="#aaa", activebackground="#555", activeforeground="white",
            relief="flat", cursor="hand2", command=self._salir_partida,
            state="disabled"  # Deshabilitado hasta que se conecte
        )
        self.btn_salir.pack(pady=(8, 15))

    # --- Conexion con el servidor ---

    def _conectar(self):
        """
        Se ejecuta cuando el jugador hace clic en "Conectar".
        Valida el nombre e inicia la conexion en un hilo separado
        para que la ventana no se congele mientras se conecta.
        """
        # Si ya esta conectado, no hacer nada
        if self.conectado:
            return

        # Obtener el nombre del campo de texto
        nombre = self.entry_nombre.get().strip()
        if not nombre:
            messagebox.showwarning("Aviso", "Ingresa un nombre para continuar.")
            return

        # Obtener host y puerto
        host = self.entry_host.get().strip()
        puerto = self.entry_puerto.get().strip()

        # Mostrar que se esta conectando
        self._set_estado("Conectando al servidor...", "#f5c518")

        # Crear un hilo separado para la conexion
        # daemon=True significa que el hilo se cierra cuando se cierra la ventana
        self.stream_thread = threading.Thread(
            target=self._hilo_conectar, args=(nombre, host, puerto), daemon=True
        )
        self.stream_thread.start()

    def _hilo_conectar(self, nombre, host, puerto):
        """
        Se ejecuta en un hilo separado. Hace la conexion real con el servidor
        y se queda escuchando eventos por el stream.
        Corre en un hilo aparte porque si no, la ventana se congelaria
        mientras espera respuestas del servidor.
        """
        try:
            # Crear la direccion completa del servidor (ejemplo: "localhost:50051")
            target = f"{host}:{puerto}"

            # Crear el canal de comunicacion (sin cifrado)
            self.channel = grpc.insecure_channel(target)

            # Crear el stub (objeto que permite llamar funciones del servidor)
            self.stub = gato_pb2_grpc.GatoStub(self.channel)

            # Marcar como conectado
            self.conectado = True

            # Actualizar la interfaz (se usa "after" para que sea seguro desde otro hilo)
            self.after(0, self._on_conectado_parcial, nombre)

            # Unirse a la partida: esto retorna un stream de eventos
            stream = self.stub.UnirsePartida(
                gato_pb2.NombreRequest(nombre=nombre)
            )

            # Loop que escucha cada evento que llega del servidor
            for evento in stream:
                # Si ya no estamos conectados, salir del loop
                if not self.conectado:
                    break
                # Procesar el evento en el hilo principal de la interfaz
                self.after(0, self._procesar_evento, evento)

        except grpc.RpcError as e:
            # Error de gRPC (conexion rechazada, timeout, etc.)
            # Solo mostrar si todavia estamos conectados (no fue una salida voluntaria)
            if self.conectado:
                self.after(0, self._error_conexion, f"Error: {e.details() if e.details() else 'No se pudo conectar'}")
        except Exception as e:
            # Otro tipo de error
            if self.conectado:
                self.after(0, self._error_conexion, f"Error: {e}")
        finally:
            # Cuando el stream termina (por cualquier razon), desconectar
            if self.conectado:
                self.after(0, self._desconectar)

    def _on_conectado_parcial(self, nombre):
        """
        Actualiza la interfaz cuando se inicia la conexion.
        Deshabilita los campos y el boton para que no se modifiquen mientras se juega.
        """
        self._set_estado("Conectando...", "#f5c518")
        self.btn_conectar.config(state="disabled", bg="#555")
        self.entry_nombre.config(state="disabled")
        self.entry_host.config(state="disabled")
        self.entry_puerto.config(state="disabled")
        self.btn_salir.config(state="normal")  # Habilitar el boton de salir

    def _error_conexion(self, msg):
        """
        Muestra un error de conexion y vuelve a habilitar los campos
        para que el jugador pueda intentar conectarse de nuevo.
        """
        self.conectado = False
        self._set_estado(msg, self.COLOR_X)
        self.btn_conectar.config(state="normal", bg=self.COLOR_BOTON)
        self.entry_nombre.config(state="normal")
        self.entry_host.config(state="normal")
        self.entry_puerto.config(state="normal")
        messagebox.showerror("Error de Conexion", msg)

    # --- Procesamiento de eventos del stream ---

    def _procesar_evento(self, evento):
        """
        Recibe un evento del servidor y actualiza la interfaz segun el tipo.
        """

        # --- EVENTO DE ESPERA ---
        if evento.tipo == gato_pb2.Evento.ESPERA:
            # Si el evento trae un ID de jugador, guardarlo
            if evento.jugador_id > 0:
                self.mi_id = evento.jugador_id
                simbolo = "X" if self.mi_id == 1 else "O"
                color = self.COLOR_X if self.mi_id == 1 else self.COLOR_O
                nombre = self.entry_nombre.get().strip()
                # Mostrar la informacion del jugador
                self.lbl_jugador.config(
                    text=f"{nombre}  -  Jugador {self.mi_id}  ({simbolo})",
                    fg=color
                )
            # Mostrar el mensaje de espera
            self._set_estado(evento.mensaje, "#f5c518")

        # --- EVENTO DE INICIO ---
        elif evento.tipo == gato_pb2.Evento.INICIO:
            self.mi_id = evento.jugador_id      # Guardar nuestro ID
            self.partida_terminada = False        # La partida esta en curso
            self.tablero_estado = [0] * 9        # Reiniciar el tablero local
            self._limpiar_tablero()               # Limpiar los botones visualmente

            # Actualizar la etiqueta del jugador
            simbolo = "X" if self.mi_id == 1 else "O"
            color = self.COLOR_X if self.mi_id == 1 else self.COLOR_O
            nombre = self.entry_nombre.get().strip()
            self.lbl_jugador.config(
                text=f"{nombre}  -  Jugador {self.mi_id}  ({simbolo})",
                fg=color
            )

            # Si es nuestro turno, habilitar el tablero
            if self.mi_id == evento.turno:
                self.mi_turno = True
                self._set_estado("Partida iniciada! Es tu turno", "#4caf50")
                self._activar_tablero(True)
            else:
                self.mi_turno = False
                self._set_estado("Partida iniciada! Esperando al oponente...", "#f5c518")
                self._activar_tablero(False)

        # --- EVENTO DE MOVIMIENTO ---
        elif evento.tipo == gato_pb2.Evento.MOVIMIENTO:
            # Actualizar el tablero con el estado que mando el servidor
            tablero = list(evento.tablero)
            self.tablero_estado = tablero
            self._actualizar_tablero(tablero)

            # Si ahora es nuestro turno, habilitar el tablero
            if self.mi_id == evento.turno:
                self.mi_turno = True
                self._set_estado("Es tu turno!", "#4caf50")
                self._activar_tablero(True)
            else:
                self.mi_turno = False
                self._set_estado("Turno del oponente...", "#f5c518")
                self._activar_tablero(False)

        # --- EVENTO DE FIN DE PARTIDA ---
        elif evento.tipo == gato_pb2.Evento.FIN_PARTIDA:
            self.partida_terminada = True
            tablero = list(evento.tablero)
            self.tablero_estado = tablero
            self._actualizar_tablero(tablero)   # Mostrar el tablero final
            self._activar_tablero(False)         # Deshabilitar todas las casillas

            # Determinar el resultado y mostrarlo
            ganador = evento.ganador
            if ganador == 3:
                # Empate
                self._set_estado("EMPATE!", self.COLOR_EMPATE)
                titulo = "Empate"
                msg = "La partida termino en empate!"
            elif ganador == self.mi_id:
                # Ganamos
                self._set_estado("GANASTE!", self.COLOR_GANADOR)
                titulo = "Victoria!"
                msg = "Felicidades, has ganado la partida!"
                self._resaltar_ganador(tablero, ganador)  # Resaltar casillas ganadoras
            else:
                # Perdimos
                self._set_estado("Perdiste...", self.COLOR_X)
                titulo = "Derrota"
                msg = "Has perdido esta partida. Intentalo de nuevo!"
                self._resaltar_ganador(tablero, ganador)

            # Esperar medio segundo y luego preguntar si quiere jugar otra vez
            self.after(500, lambda: self._preguntar_reinicio(titulo, msg))

    # --- Logica de movimiento ---

    def _hacer_movimiento(self, posicion):
        """
        Se ejecuta cuando el jugador hace clic en una casilla del tablero.
        Valida que sea su turno y envia el movimiento al servidor en un hilo aparte.
        """
        # No hacer nada si no es nuestro turno, la partida termino, o no hay conexion
        if not self.mi_turno or self.partida_terminada or not self.stub:
            return

        # Marcar que ya no es nuestro turno (para evitar doble clic)
        self.mi_turno = False
        self._activar_tablero(False)  # Deshabilitar el tablero mientras se procesa
        self._set_estado("Enviando movimiento...", "#aaa")

        # Enviar el movimiento en un hilo separado para no congelar la interfaz
        threading.Thread(
            target=self._hilo_mover, args=(posicion,), daemon=True
        ).start()

    def _hilo_mover(self, posicion):
        """
        Envia el movimiento al servidor en un hilo separado.
        Si el servidor rechaza el movimiento, avisa al jugador.
        """
        try:
            # Llamar a la funcion remota Mover del servidor
            resp = self.stub.Mover(
                gato_pb2.MoverRequest(jugador=self.mi_id, posicion=posicion)
            )
            # Si el movimiento no fue valido, avisar
            if not resp.exito:
                self.after(0, self._movimiento_invalido)
        except Exception as e:
            self.after(0, self._set_estado, f"Error: {e}", self.COLOR_X)

    def _movimiento_invalido(self):
        """
        Se ejecuta si el servidor rechazo el movimiento.
        Vuelve a habilitar el tablero para que el jugador intente otra casilla.
        """
        self.mi_turno = True
        self._set_estado("Movimiento invalido. Intenta otra casilla.", self.COLOR_X)
        self._activar_tablero(True)

    # ─── Reinicio / Salida ───────────────────────────────────

    def _preguntar_reinicio(self, titulo, msg):
        """
        Muestra una ventana preguntando si quiere jugar otra vez.
        Envia la respuesta al servidor.
        """
        # Mostrar dialogo de Si/No
        respuesta = messagebox.askyesno(titulo, f"{msg}\n\nQuieres jugar otra vez?")

        # Enviar la decision al servidor en un hilo aparte
        if self.stub:
            threading.Thread(
                target=self._hilo_confirmar_reinicio, args=(respuesta,), daemon=True
            ).start()

        # Si dijo que no, desconectarse
        if not respuesta:
            self._desconectar()

    def _hilo_confirmar_reinicio(self, quiere_jugar):
        """
        Envia al servidor la decision del jugador sobre jugar otra vez.
        """
        try:
            self.stub.ConfirmarReinicio(gato_pb2.ReinicioRequest(
                jugador_id=self.mi_id,
                quiere_jugar=quiere_jugar
            ))
        except Exception:
            pass  # Si falla, no hacer nada (probablemente ya se desconecto)

    def _salir_partida(self):
        """
        Se ejecuta cuando el jugador hace clic en "Salir de la partida".
        Avisa al servidor y se desconecta.
        """
        if self.stub and self.conectado:
            threading.Thread(target=self._hilo_salir, daemon=True).start()
        self._desconectar()

    def _hilo_salir(self):
        """
        Avisa al servidor que el jugador se va.
        """
        try:
            self.stub.SalirJugador(gato_pb2.IdResponse(jugador_id=self.mi_id))
        except Exception:
            pass

    def _desconectar(self):
        """
        Limpia todo el estado de la conexion y vuelve la interfaz
        a su estado inicial (como si acabara de abrir la ventana).
        """
        self.conectado = False
        self.stub = None
        self.mi_turno = False
        self._limpiar_tablero()
        self._activar_tablero(False)
        self._set_estado("Desconectado del servidor", "#aaa")
        self.lbl_jugador.config(text="")

        # Volver a habilitar los campos de conexion
        self.btn_conectar.config(state="normal", bg=self.COLOR_BOTON)
        self.entry_nombre.config(state="normal")
        self.entry_host.config(state="normal")
        self.entry_puerto.config(state="normal")
        self.btn_salir.config(state="disabled")

        # Cerrar el canal de comunicacion
        if self.channel:
            try:
                self.channel.close()
            except Exception:
                pass
            self.channel = None

    # --- Metodos de utilidad para la interfaz ---

    def _set_estado(self, texto, color="#eaeaea"):
        """
        Cambia el texto y color del label de estado.
        Es una funcion auxiliar para no repetir codigo.
        """
        self.lbl_estado.config(text=texto, fg=color)

    def _limpiar_tablero(self):
        """
        Vuelve todas las casillas del tablero a su estado vacio.
        Borra los textos (X/O) y restaura los colores originales.
        """
        self.tablero_estado = [0] * 9
        for btn in self.botones:
            btn.config(text="", bg=self.COLOR_VACIO, fg="white")

    def _actualizar_tablero(self, tablero):
        """
        Actualiza los botones del tablero para reflejar el estado actual.
        Pone X, O o nada en cada casilla y ajusta los colores.
        """
        # Diccionarios para convertir numeros a texto y colores
        simbolos = {0: "", 1: "X", 2: "O"}
        colores = {0: "white", 1: self.COLOR_X, 2: self.COLOR_O}

        for i, val in enumerate(tablero):
            self.botones[i].config(text=simbolos[val], fg=colores[val])
            # Las casillas ocupadas se ponen de un color un poco diferente
            if val != 0:
                self.botones[i].config(bg="#162447")

    def _activar_tablero(self, activo):
        """
        Habilita o deshabilita los botones del tablero.
        Solo se habilitan las casillas que estan vacias (no las que ya tienen X u O).
        """
        for i, btn in enumerate(self.botones):
            if activo and self.tablero_estado[i] == 0:
                # Casilla vacia y es nuestro turno: habilitarla
                btn.config(state="normal", cursor="hand2")
            else:
                # Casilla ocupada o no es nuestro turno: deshabilitarla
                btn.config(state="disabled", cursor="arrow")

    def _resaltar_ganador(self, tablero, ganador):
        """
        Resalta en color dorado las 3 casillas que formaron la linea ganadora.
        Busca cual de las combinaciones ganadoras se cumplio y las pinta.
        """
        # Todas las combinaciones ganadoras posibles
        victorias = [
            [0, 1, 2], [3, 4, 5], [6, 7, 8],  # Filas
            [0, 3, 6], [1, 4, 7], [2, 5, 8],  # Columnas
            [0, 4, 8], [2, 4, 6]              # Diagonales
        ]

        for a, b, c in victorias:
            # Si las 3 casillas tienen el simbolo del ganador
            if tablero[a] == ganador and tablero[b] == ganador and tablero[c] == ganador:
                # Pintarlas de dorado
                for idx in [a, b, c]:
                    self.botones[idx].config(bg=self.COLOR_GANADOR, fg="#1a1a2e")
                break  # Ya encontramos la linea ganadora, no buscar mas

    def _al_cerrar(self):
        """
        Se ejecuta cuando el jugador cierra la ventana con la X.
        Cierra la conexion y destruye la ventana.
        """
        self.conectado = False  # Marcar como desconectado para detener el stream

        # Cerrar el canal de comunicacion si existe
        if self.channel:
            try:
                self.channel.close()
            except Exception:
                pass

        # Cerrar la ventana
        self.destroy()


# ============================================================
# MAIN: punto de entrada del programa
# ============================================================
if __name__ == "__main__":
    app = GatoGUI()    # Crear la ventana
    app.mainloop()      # Iniciar el loop de la interfaz (mantiene la ventana abierta)
