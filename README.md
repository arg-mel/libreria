# Librería

Proyecto de Desarrollo Web FullStack 2 hecho con Django, PostgreSQL y Docker Compose.
Tiene registro e ingreso con correo (django-allauth) y con redes sociales.

## Requisitos

- Docker Desktop (con Docker Compose)
- Git
- Python 3 (solo para generar la clave secreta)

## Arrancar el proyecto desde cero

1. Clona el repositorio y entra a la carpeta:

   ```bash
   git clone https://github.com/arg-mel/libreria.git
   cd libreria
   ```

   El nombre de la carpeta forma parte del nombre de los contenedores y del
   volumen de la base de datos. Si ya tienes otra copia llamada `libreria`,
   clónala con otro nombre (`git clone ... libreria-prueba`) para que no
   compartan la misma base.

2. Crea tu archivo `.env` a partir del ejemplo:

   ```bash
   cp .env.ejemplo .env
   ```

3. Genera una clave secreta y pégala en `SECRET_KEY=` dentro de `.env`:

   ```bash
   python3 -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

4. (Opcional) Si quieres ingresar con redes sociales, pon en `.env` el
   `CLIENT_ID` y el `SECRET` de cada proveedor que configuraste. Los que dejes
   vacíos no muestran su botón. La URL de retorno de cada aplicación OAuth es
   `http://127.0.0.1:8000/cuentas/<proveedor>/login/callback/`
   (por ejemplo `.../cuentas/github/login/callback/`).

5. Construye y arranca los contenedores:

   ```bash
   docker compose up -d --build
   ```

6. Crea las tablas y un superusuario:

   ```bash
   docker compose exec web python manage.py migrate
   docker compose exec web python manage.py createsuperuser
   ```

7. Abre http://127.0.0.1:8000/ (usa `127.0.0.1`, no `localhost`, para que
   coincida con las URLs de retorno de OAuth).

## Variables de entorno

| Variable | Para qué sirve |
| --- | --- |
| `DEBUG` | `True` en desarrollo. Si no se define vale `False`. |
| `SECRET_KEY` | Clave secreta de Django. Obligatoria, sin valor por defecto. |
| `PUERTO` | Puerto de tu computadora donde se publica el sitio. Si no se define vale `8000`. |
| `DATABASE_URL` | Conexión a PostgreSQL en formato URL. |
| `POSTGRES_PASSWORD` | Contraseña con la que se crea la base la primera vez. Debe coincidir con la de `DATABASE_URL`. |
| `<PROVEEDOR>_CLIENT_ID` / `<PROVEEDOR>_SECRET` | Llaves de Discord, GitHub, GitLab y Google. |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | Envío real de correos (OCI Email Delivery). Si se dejan vacías, los correos se muestran en la consola (`docker compose logs web`). |

### Correos reales con OCI Email Delivery

Para enviar correos de verdad agrega a `.env` (con tus datos de OCI):

```
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.email.<region>.oci.oraclecloud.com
EMAIL_PORT=465
EMAIL_USE_SSL=True
EMAIL_HOST_USER=<usuario SMTP de OCI>
EMAIL_HOST_PASSWORD='<contraseña SMTP, entre comillas simples>'
DEFAULT_FROM_EMAIL="Librería <remitente-aprobado@tu-dominio>"
```

Prueba el envío con:

```bash
docker compose exec web python manage.py sendtestemail tu-correo@ejemplo.com
```

### Confirmación de correo obligatoria

Para entrar por `/cuentas/login/` el correo debe estar confirmado. El
superusuario creado con `createsuperuser` no lo tiene: entra a `/admin/` →
Direcciones de correo electrónico → Agregar, con su correo, Verificado y Principal.

Cada vez que cambies `.env`, aplica los cambios con:

```bash
docker compose up -d
```

Si cambias `PUERTO`, por ejemplo a `8001`, el sitio queda en
http://127.0.0.1:8001/ (recuerda que las URLs de retorno de OAuth usan el puerto).

## Pruebas

```bash
docker compose exec web python manage.py test
```

Las pruebas no dependen de las llaves que tengas en tu `.env`.

## Apagar

```bash
docker compose down
```

Con `docker compose down -v` también se borra la base de datos.
