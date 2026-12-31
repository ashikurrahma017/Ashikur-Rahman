DEPLOY ON RENDER
1. Create a free Postgres database at neon.com and copy its connection string.
2. Put app.py and requirements.txt in a GitHub repository.
3. On Render: New > Web Service > choose the repository.
   Build command: pip install -r requirements.txt
   Start command: gunicorn app:app
4. Add environment variables:
   DATABASE_URL   = the Neon connection string
   ADMIN_PASSWORD = a long password you choose
   SECRET_KEY     = a long random string
5. Open yoursite.onrender.com/admin to edit. The CV is at /cv.

RUN ON YOUR COMPUTER
pip install -r requirements.txt
Set ADMIN_PASSWORD, then run: flask --app app run
