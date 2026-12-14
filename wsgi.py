"""Entry point.

Local:          python wsgi.py            (http://127.0.0.1:5000)
Flask CLI:      flask --app wsgi seed
PythonAnywhere: the WSGI configuration file imports `application` from here (see README).
"""

from smarthire import create_app

app = application = create_app()

if __name__ == "__main__":
    app.run(debug=app.config["ENVIRONMENT"] == "development", use_reloader=False)
