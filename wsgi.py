import os

from app import create_app

app = create_app(os.getenv("APP_ENV"))

if __name__ == "__main__":
    # For local debugging only; in production use gunicorn
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")))

