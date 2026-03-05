# Usar Python 3.13 como base (la misma version que tienes en tu maquina)
FROM python:3.13-slim

# Crear el directorio de trabajo dentro del contenedor
WORKDIR /app

# Copiar el archivo de dependencias y instalarlas
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar todos los archivos del proyecto al contenedor
COPY . .

# Generar los archivos de gRPC a partir del .proto
# (por si acaso, para que siempre esten actualizados)
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. gato.proto

# Render asigna el puerto en la variable PORT, el servidor la lee automaticamente
# Comando para arrancar el servidor
CMD ["python", "Server.py"]
