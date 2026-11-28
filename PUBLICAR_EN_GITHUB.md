# Publicar Smart Dairy Frío en GitHub

Esta es una copia preparada para compartir el código fuente. El ZIP original no se modifica. Se conservan los módulos, plantillas, integraciones y documentos del proyecto. Se excluyen el entorno virtual, las cachés, la base de datos local y `.env`, que puede contener secretos.

## 1. Crear el repositorio
1. Entra en https://github.com e inicia sesión.
2. Pulsa **New repository**.
3. Nombre sugerido: `smart-dairy-frio`.
4. Selecciona **Public** para que tu docente pueda revisar el código sin iniciar sesión.
5. No marques la creación automática de README, `.gitignore` ni licencia.
6. Pulsa **Create repository**.

## 2. Subir desde Visual Studio Code (Windows)
1. Descomprime `smart_dairy_frio_github.zip`.
2. Abre la carpeta `smart_dairy_frio_github` en Visual Studio Code.
3. Abre **Terminal → Nuevo terminal**.
4. Ejecuta los comandos siguientes y reemplaza `TU_USUARIO` por tu usuario de GitHub:

```powershell
git init
git add .
git status
git commit -m "Publicación inicial de Smart Dairy Frío"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/smart-dairy-frio.git
git push -u origin main
```

Antes del commit revisa `git status`: no deben aparecer `.env` ni `db.sqlite3`.

## 3. Si Git solicita configurar tu identidad
```powershell
git config --global user.name "Tu nombre"
git config --global user.email "tu-correo@example.com"
```

## 4. Si ya existe un remoto llamado origin
```powershell
git remote -v
git remote set-url origin https://github.com/TU_USUARIO/smart-dairy-frio.git
git push -u origin main
```
Usa `git remote set-url` solo si la dirección existente es incorrecta.

## 5. Compartir con tu docente
Al terminar `git push`, abre el repositorio y copia la dirección: `https://github.com/TU_USUARIO/smart-dairy-frio`.

## Importante
GitHub guarda y muestra el código, pero no ejecuta por sí solo la aplicación Django. Para que el docente pueda usarla mediante un enlace web, se necesita desplegar Django en un servicio de alojamiento y configurar allí las variables de entorno y la base de datos. Nunca publiques contraseñas, tokens ni claves API. Si alguna credencial real ya se publicó, cámbiala desde el servicio que la emitió.
