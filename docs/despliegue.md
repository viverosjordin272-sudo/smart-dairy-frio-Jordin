# Publicar el aplicativo con un enlace (PythonAnywhere, gratis)

La rúbrica pide un **aplicativo web funcional en link con su base de datos**. PythonAnywhere da un dominio `https://<usuario>.pythonanywhere.com` con HTTPS, necesario para la voz y para escanear el QR con la cámara.

1. Cree una cuenta gratuita en pythonanywhere.com (plan *Beginner*).
2. **Files** → suba `lacteos_upec.zip`. En **Consoles → Bash**:
   ```bash
   unzip lacteos_upec.zip && cd lacteos_upec
   mkvirtualenv --python=python3.11 lacteos
   pip install -r requirements-min.txt numpy pandas scikit-learn whitenoise
   cp .env.example .env && nano .env
   ```
   En `.env` cambie: `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY=<texto largo aleatorio>`, `DJANGO_ALLOWED_HOSTS=<usuario>.pythonanywhere.com`, `CSRF_TRUSTED_ORIGINS=https://<usuario>.pythonanywhere.com` y `DOMINIO_PUBLICO=https://<usuario>.pythonanywhere.com` (así los QR apuntan al enlace público).
3. Base de datos. Puede usar SQLite, que no requiere nada más. Para MySQL: en la pestaña **Databases** cree la base `<usuario>$lacteos`, y en `.env` ponga `DB_ENGINE=mysql`, `DB_NAME=<usuario>$lacteos`, `DB_USER=<usuario>`, `DB_HOST=<usuario>.mysql.pythonanywhere-services.com` y la clave. Después ejecute `pip install mysqlclient`.
4. Prepare los datos:
   ```bash
   python manage.py makemigrations core lacteos
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py cargar_demo --limpiar        # solo para la demostración
   ```
5. **Web → Add a new web app → Manual configuration → Python 3.11**.
   - *Source code*: `/home/<usuario>/lacteos_upec`
   - *Virtualenv*: `/home/<usuario>/.virtualenvs/lacteos`
   - En el archivo WSGI, borre todo y deje:
     ```python
     import os, sys
     sys.path.insert(0, "/home/<usuario>/lacteos_upec")
     os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
     from django.core.wsgi import get_wsgi_application
     application = get_wsgi_application()
     ```
   - *Static files*: URL `/static/` → directorio `/home/<usuario>/lacteos_upec/staticfiles`
   - **Reload**.
6. Tareas programadas (pestaña **Tasks**, cada hora en el plan gratuito):
   `cd ~/lacteos_upec && ~/.virtualenvs/lacteos/bin/python manage.py recalcular_vida_util`

Limitaciones del plan gratuito: no admite procesos permanentes, así que `escuchar_mqtt` no puede quedar corriendo, y solo permite salir a Internet hacia una lista de sitios. Por eso los sensores deben enviar por **HTTP** a `https://<usuario>.pythonanywhere.com/api/lecturas/`, ya sea desde Node-RED en la PC del laboratorio o con un *webhook* de Vento. Para MQTT directo, use una VPS (Render, Railway u Oracle Cloud) con `gunicorn config.wsgi` y `escuchar_mqtt` como servicio.
