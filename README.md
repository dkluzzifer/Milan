# Revolico Auto-Renew

Aplicación profesional en Python + Playwright para renovar automáticamente
**tus propios anuncios** en Revolico. Pensada para uso autorizado sobre cuentas
propias: gestiona el login persistente, detecta anuncios renovables,
ejecuta la acción "Renovar" / "Reanudar" con tiempos humanizados y reporta
los resultados.

> ⚠️ Úsalo solo con cuentas y anuncios sobre los que tengas autorización.

---

## Características

- **Login persistente** con `storage_state` de Playwright (un único login y se
  reutiliza en cada ciclo). Re-login automático si la sesión expira.
- **Detección flexible** de tarjetas de anuncios (varios layouts soportados) y
  del botón de "Renovar / Reanudar / Reactivar / Republicar".
- **Confirmación automática** de popups y diálogos (DOM y `window.confirm`).
- **Humanización**: delays aleatorios, jitter en la programación, mecanografía
  carácter a carácter, micromovimientos del ratón.
- **Programador asíncrono** con intervalo configurable (horas) y jitter en
  minutos.
- **Multi-cuenta** vía `config.json -> accounts`.
- **Logs rotados por día** + capturas automáticas en errores + reportes JSON
  por ciclo.
- **Notificaciones Telegram** opcionales (éxito y errores).
- **Soporte de proxy** opcional.
- **Reintentos con backoff** exponencial.

---

## Estructura

```
.
├── main.py                    # CLI principal
├── auth.py                    # alias top-level → src.auth
├── ads_manager.py             # alias top-level → src.ads_manager
├── scheduler.py               # alias top-level → src.scheduler
├── logger.py                  # alias top-level → src.logger
├── config.json                # configuración real (editar)
├── config.json.example        # plantilla de configuración
├── requirements.txt
├── README.md
└── src/
    ├── __init__.py
    ├── config.py              # carga y validación de config
    ├── logger.py              # logging coloreado y rotado
    ├── humanizer.py           # delays/clicks/typing humanizados
    ├── auth.py                # login persistente Playwright
    ├── ads_manager.py         # detección y renovación de anuncios
    ├── runner.py              # ejecución de un ciclo completo
    ├── scheduler.py           # bucle programado con jitter
    └── notifier.py            # integración Telegram
```

Las carpetas `logs/`, `screenshots/`, `reports/` y `storage/` se crean
automáticamente.

---

## Instalación

Requiere **Python 3.10+**.

```bash
# 1. Clona el repositorio y entra en él
git clone <repo>
cd Milan

# 2. Crea y activa un entorno virtual
python3 -m venv .venv
source .venv/bin/activate          # Linux / macOS
# .venv\Scripts\activate           # Windows

# 3. Instala dependencias
pip install -r requirements.txt

# 4. Instala los binarios de Chromium para Playwright
python -m playwright install chromium

# 5. Copia la plantilla y edítala con tus datos
cp config.json.example config.json
$EDITOR config.json
```

---

## Configuración (`config.json`)

| Sección                | Campo                       | Descripción                                              |
| ---------------------- | --------------------------- | -------------------------------------------------------- |
| `revolico.credentials` | `email`, `password`         | Credenciales de tu cuenta autorizada                     |
| `revolico.session_file`| ruta                        | Archivo de sesión persistente                            |
| `schedule.interval_hours` | número                  | Cada cuántas horas se ejecuta un ciclo                   |
| `schedule.jitter_minutes` | número                  | Aleatoriedad ± minutos sobre el intervalo                |
| `schedule.max_renewals_per_cycle` | número            | Tope de renovaciones por ciclo                           |
| `humanization.*`       | ms                          | Rangos de delays para acciones, tipeo y carga de página  |
| `browser.headless`     | bool                        | Modo sin ventana                                         |
| `browser.proxy.enabled`| bool                        | Activa el uso de proxy                                   |
| `telegram.*`           | token / chat_id / flags     | Notificaciones                                           |
| `accounts[]`           | array                       | Multi-cuenta (sobreescribe `credentials` si está)        |

---

## Uso

```bash
# Ejecutar un solo ciclo (ideal para probar)
python main.py run-once

# Iniciar el scheduler (loop continuo con intervalo configurado)
python main.py schedule

# Forzar nuevo login eliminando la sesión guardada
python main.py reset-session

# Probar la integración con Telegram
python main.py test-telegram

# Restringir a una cuenta concreta dentro de accounts[]
python main.py run-once --account principal

# Usar otro archivo de configuración
python main.py schedule --config config.local.json
```

### Cómo dejarlo corriendo en producción

**Linux con systemd** (recomendado):

```ini
# /etc/systemd/system/revolico-auto-renew.service
[Unit]
Description=Revolico Auto-Renew
After=network-online.target

[Service]
Type=simple
WorkingDirectory=/opt/revolico-auto-renew
ExecStart=/opt/revolico-auto-renew/.venv/bin/python main.py schedule
Restart=on-failure
RestartSec=30
User=revolico

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now revolico-auto-renew
journalctl -u revolico-auto-renew -f
```

**Docker** (ejemplo mínimo):

```bash
docker run -d --name revolico \
  -v "$PWD":/app -w /app \
  mcr.microsoft.com/playwright/python:v1.49.1 \
  bash -c "pip install -r requirements.txt && python main.py schedule"
```

---

## Logs y reportes

- `logs/revolico.log` — log rotado diario.
- `screenshots/*.png` — capturas automáticas en cualquier error o flujo
  inesperado (login fallido, click sin confirmar, etc.).
- `reports/report_<cuenta>_<timestamp>.json` — reporte por ciclo:

```json
{
  "account": "principal",
  "generated_at": "2026-04-25T15:00:00Z",
  "total": 7,
  "successful": 6,
  "failed": 1,
  "items": [
    {
      "ad_id": "12345678",
      "title": "Bicicleta de montaña",
      "success": true,
      "message": "renovado",
      "timestamp": "2026-04-25T15:00:09Z"
    }
  ]
}
```

---

## Buenas prácticas para mantener estabilidad

1. **No reduzcas los delays**. Los rangos por defecto evitan patrones
   detectables. Bajarlos puede provocar bloqueos.
2. **Usa `headless: false` solo para depurar**. En producción, headless ahorra
   recursos.
3. **Mantén un `interval_hours` razonable** (≥ 4–6h). Renovar más a menudo no
   añade valor real y aumenta el riesgo de detección.
4. **Multi-cuenta con sesiones separadas**: cada cuenta debe tener su propio
   `session_file` para evitar mezclar cookies.
5. **Revisa periódicamente las capturas** en `screenshots/` — son el mejor
   indicador temprano de cambios en la UI de Revolico.
6. **Configura Telegram** para recibir alertas de errores graves sin tener
   que vigilar los logs.
7. **Versiona `config.json.example`, nunca `config.json`** (ya está en
   `.gitignore` el patrón `.env`; añade `config.json` a tu `.gitignore` local
   si tu repo es público).
8. **Actualiza Playwright periódicamente** (`pip install -U playwright &&
   python -m playwright install chromium`) para mantener fingerprint moderno.
9. **Usa proxy residencial** si manejas muchas cuentas o renuevas con alta
   frecuencia.
10. **Si Revolico introduce captcha**, detén la automatización y resuelve
    manualmente — el sistema no intenta saltarse captchas.

---

## Roadmap

- Panel web admin (`reports/` servido por FastAPI).
- Exportación CSV de reportes.
- Detección de anuncios "próximos a expirar" por fecha (no solo por botón).
- Soporte de 2FA por correo / SMS.
