Para que os funcione la página web a nivel local, lo primero que tenéis que hacer es:

1. Descargar PHP en este link:
https://windows.php.net/download/
Seleccionáis la versión PHP 8.4 (8.4.7) y descargáis el .zip.

Luego yo he extríado el zip en C:\php. 
Una vez extraído, buscáis php.ini y lo abrís con bloc de notas para modificar estos parámetros.

extension=curl
extension=fileinfo
extension=openssl

curl.cainfo = "C:\php\extras\ssl\cacert.pem"
openssl.cafile = "C:\php\extras\ssl\cacert.pem"

upload_max_filesize = 10M
post_max_size = 10M
max_execution_time = 300
memory_limit = 256M

Al principio os aparecerá así: ;extension=ftp (Eliminar el ; del principio ya que está comentado incialmente).

2. Descargar los permisos SSL:

Seguir este tutorial para tener los permisos y evitar este error: cURL error 60: SSL certificate problem: unable to get local issuer certificate

Tutorial: https://github.com/FilipQL/cacert.pem

3. Descargar Composer

En este link descargáis el composer, necesario para que PHP pueda tener conexión con Google Cloud: https://getcomposer.org/download/


Una vez descargado el composer: deberemos crear un archivo composer.json con lo siguiente:
{
    "require": {
        "google/cloud-storage": "^1.30"
    }
}

A vecces puede dar errores y no encuentra algun archivo del composer, para ese caso volver a ejecutar composer install

Luego en el terminal accedéis a la ruta donde está el proyecto y ejecutáis esto: composer install

Con esto, os creará una carpeta vendor y composer.lock.

4. Ejecutar la página

Para ver el Frontend, desde el terminal tenéis que ejecutar php -S localhost:8000
Luego en google o donde querais, en el URL poneis localhost:8000.

El puerto es indiferente creo, yo he usado 8000 y 8080.


