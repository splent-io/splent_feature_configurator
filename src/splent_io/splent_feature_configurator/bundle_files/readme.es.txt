__PRODUCT__
===========

Este es tu producto. Funciona en tu ordenador y solo necesita Docker.


1. INSTALA DOCKER

   Si no lo tienes, descarga Docker Desktop e instálalo.
   https://docs.docker.com/get-docker/
   Ábrelo y espera a que diga que está en marcha.


2. DESCOMPRIME ESTA CARPETA

   Saca primero la carpeta entera del zip. Desde dentro no funciona.


3. ARRÁNCALO

   Windows   doble clic en  start.cmd
             Si Windows muestra un aviso azul, pulsa «Más información» y
             luego «Ejecutar de todas formas». Sale con cualquier script
             que descargas.
   Mac       abre la aplicación Terminal, escribe  sh  y un espacio,
             arrastra  start.command  a esa ventana y pulsa Intro
   Linux     ejecuta  ./start.sh  en una terminal

   La primera vez construye el producto, tarda varios minutos y necesita
   internet. Después arranca en segundos.
   Cuando está listo, se abre en tu navegador.


4. CREA TU CUENTA

   Un producto nuevo no tiene cuentas. Con el producto en marcha, abre
   create-account  igual que en el paso 3. Te pide tu correo y una
   contraseña, dos veces. Mientras escribes la contraseña no se ve nada.
   Después vuelve al navegador e inicia sesión.


5. PÁRALO

   Igual que en el paso 3, con  stop  en lugar de  start.
   Tus datos se conservan y siguen ahí cuando lo vuelves a arrancar.


SI ALGO FALLA

   «Docker is not running»
       Abre Docker Desktop, espera a que esté en marcha y arranca otra vez.

   «port is already allocated» o «address already in use»
       Otro programa usa ese puerto. Abre el archivo product/deploy/.env con
       un editor de texto, añade esta línea al final y arranca otra vez.
       SPLENT_WEB_PORT=8080

   «needs something only you can give it»
       Alguna feature usa un servicio de otra empresa y necesita su clave.
       Escríbela en product/deploy/.env, donde dice el mensaje, y arranca
       otra vez.

   Para empezar de cero
       Borra la carpeta product y arranca otra vez. La base de datos no está
       en esa carpeta y conserva su contraseña antigua, así que bórrala
       también. Esto elimina todo lo que guardaste en el producto.
       docker compose -p __PRODUCT___deploy down --volumes


QUÉ HAY AQUÍ

   start, stop, create-account      lo que usas tú
   setup            lo que construye el producto la primera vez
   product          el producto, una vez construido. Es un producto SPLENT
                    normal, puedes llevarlo a un workspace de SPLENT y
                    seguir desarrollándolo. Sus ajustes y contraseñas están
                    en product/deploy/.env, así que no compartas ese archivo.

Más en https://docs.splent.io
