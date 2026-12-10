#!/usr/bin/env bash
# Respaldo diario de la Librería: base de datos y portadas.
# Uso en el servidor: cp servidor/respaldar.sh ~/respaldar.sh && chmod +x ~/respaldar.sh
set -euo pipefail

PROYECTO=/srv/libreria
DESTINO="$HOME/respaldos"
FECHA=$(date +%F)
DIAS=7

mkdir -p "$DESTINO"
cd "$PROYECTO"

# Base de datos: -T para que la salida no pase por una terminal
docker compose exec -T db pg_dump -U postgres postgres > "$DESTINO/libreria-$FECHA.sql"

# Portadas: se copian del contenedor y se empaquetan
TEMPORAL=$(mktemp -d)
docker compose cp web:/code/media "$TEMPORAL/media"
tar -czf "$DESTINO/media-$FECHA.tar.gz" -C "$TEMPORAL" media
rm -rf "$TEMPORAL"

# Solo los respaldos de los últimos $DIAS días
find "$DESTINO" -maxdepth 1 -type f \( -name 'libreria-*.sql' -o -name 'media-*.tar.gz' \) \
    -mtime +$((DIAS - 1)) -delete

echo "$(date '+%F %T') Respaldo listo: libreria-$FECHA.sql y media-$FECHA.tar.gz"
