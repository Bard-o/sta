# Despliegue en un droplet

Guía para tener STA en internet con HTTPS en un solo servidor (issue #283). Usa el compose de desarrollo más `docker-compose.prod.yml`, que no publica Postgres ni el backend, quita la recarga en caliente y sirve el frontend compilado con Caddy.

Para una demo de unos días alcanza un droplet de DigitalOcean con **2 vCPU, 4 GB de RAM y 80 GB de disco** (el entorno de referencia del SRS, RNF-01). Cuesta unos US$ 0,036 por hora (US$ 24 al mes, con tope).

## 1. Crear el droplet

- Imagen Ubuntu 24.04 LTS, plan Basic de 2 vCPU y 4 GB, región Nueva York o Atlanta, autenticación con tu llave SSH.
- **No actives** backups ni snapshots (se cobran aparte).
- Crea un Cloud Firewall que permita entrada solo por **22** (tu IP, si puedes), **80** y **443**, y asígnalo al droplet. Postgres, el backend y Mailpit no deben quedar abiertos.
- Para HTTPS sin comprar un dominio, usa `<ip-con-guiones>.sslip.io`. Por ejemplo, la IP `203.0.113.10` es `203-0-113-10.sslip.io`.

## 2. Preparar el servidor

Entra como root y crea un usuario normal. Debe tener uid 1000, porque el contenedor del frontend escribe `frontend/dist` con ese uid:

```bash
adduser --disabled-password --gecos "" sta
usermod -aG sudo sta
rsync --archive --chown=sta:sta ~/.ssh /home/sta
curl -fsSL https://get.docker.com | sh
usermod -aG docker sta
id -u sta   # debe imprimir 1000
```

Sal y vuelve a entrar como `sta`.

## 3. Configurar

```bash
git clone https://github.com/Bard-o/sta.git && cd sta
cp deploy/prod.env.example .env
openssl rand -hex 32     # para JWT_SECRET; repítelo para la contraseña de la base
nano .env                # reemplaza todos los <marcadores>
```

- `SITE_ADDRESS` y `FRONTEND_URL` llevan el mismo nombre (con `https://` en la segunda).
- La `LLM_API_KEY` y las contraseñas solo viven en este `.env`. No lo subas al repo.
- Sin HTTPS (`SITE_ADDRESS=:80`) pon `COOKIE_SECURE=false`, o las sesiones no funcionan.

## 4. Arrancar

```bash
docker compose run --rm --no-deps frontend npm run build   # compila frontend/dist
docker compose up -d --build
docker compose ps                                            # backend y db en healthy
```

La primera vez, Caddy tarda unos segundos en obtener el certificado. El backend migra la base y crea el usuario `root` con la contraseña del `.env`.

## 5. Pruebas de humo

```bash
curl -s https://<tu-nombre>/api/v1/health     # {"estado":"ok","base_de_datos":"ok"}
```

En el navegador: abre `https://<tu-nombre>`, inicia sesión como `root`, abre una ruta interna con F5 (por ejemplo `/buscar`) y escríbele al chatbot. Desde fuera del servidor, estos deben fallar: `http://<ip>:8000`, `<ip>:5432` y `<ip>:8025`.

Los correos que envía el sistema los recibe Mailpit, que solo escucha en `127.0.0.1`. Para verlos, desde tu computador:

```bash
ssh -L 8025:127.0.0.1:8025 sta@<ip-del-droplet>   # y abre http://localhost:8025
```

## 6. Datos

La base nace vacía: solo existe el usuario `root`. Crea los administradores y los vuelos desde la interfaz. Si prefieres llevar los datos de tu máquina, ten en cuenta que traen usuarios de prueba con contraseñas débiles; no lo hagas en una instancia pública con datos reales:

```bash
docker compose exec -T db pg_dump -U sta sta | ssh sta@<ip> "cd sta && docker compose exec -T db psql -U sta sta"
```

## 7. Actualizar y apagar

```bash
git pull --ff-only
docker compose run --rm --no-deps frontend npm run build
docker compose up -d --build
```

Cuando termine la demo, **destruye el droplet** desde el panel de DigitalOcean. Apagarlo no detiene el cobro. Destruye también los snapshots y los volúmenes que hayas creado.

## Notas

- Caddy manda `X-Forwarded-For` con la IP del navegador y el backend solo le cree a la red de compose (RNF-13). Un `X-Forwarded-For` que mande el cliente se descarta.
- El gasto del chatbot corre aparte, en OpenRouter, con el tope de la clave.
- Con dos procesos del backend, el planificador usa un lock de PostgreSQL para que cada tarea corra una sola vez (`AGENTS.md`).
