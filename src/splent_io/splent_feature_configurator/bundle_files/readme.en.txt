__PRODUCT__
===========

This is your product. It runs on your computer, and all it needs is Docker.


1. INSTALL DOCKER

   If you do not have it, download Docker Desktop and install it:
   https://docs.docker.com/get-docker/
   Open it and wait until it says it is running.


2. UNZIP THIS FOLDER

   Take the whole folder out of the zip first. It does not work from inside.


3. START IT

   Windows   double click  start.cmd
             If Windows shows a blue warning, click "More info" and then
             "Run anyway". It appears for any script you download.
   Mac       open the Terminal app, type  sh  and a space, drag
             start.command  onto that window and press Enter
   Linux     run  ./start.sh  in a terminal

   The first time it builds the product, which takes several minutes and
   needs an internet connection. After that it starts in seconds.
   When it is ready, your browser opens it.


4. CREATE YOUR ACCOUNT

   A new product has no accounts. With the product running, open
   create-account  the same way as in step 3. It asks for your email and for
   a password, twice. Nothing shows while you type the password.
   Then go back to your browser and sign in.


5. STOP IT

   The same as in step 3, with  stop  instead of  start.
   Your data is kept, and it is there when you start it again.


IF SOMETHING GOES WRONG

   "Docker is not running"
       Open Docker Desktop, wait until it is running, and start again.

   "port is already allocated" or "address already in use"
       Another program uses that port. Open the file product/deploy/.env
       with a text editor, add this line at the end, and start again:
       SPLENT_WEB_PORT=8080

   "needs something only you can give it"
       Some feature uses a service of someone else and needs its key. Write
       it in product/deploy/.env, where the message says, and start again.

   To begin from scratch
       Delete the product folder and start again. The database is not in
       that folder and it keeps its old password, so delete it too. This
       erases everything you saved in the product:
       docker compose -p __PRODUCT___deploy down --volumes


WHAT IS IN HERE

   start, stop, create-account      what you use
   setup            what builds the product the first time
   product          the product, once built. It is a normal SPLENT product:
                    you can put it in a SPLENT workspace and keep
                    developing it. Its settings and passwords are in
                    product/deploy/.env, so do not share that file.

More at https://docs.splent.io
