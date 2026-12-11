from flask import Flask

from app.routes import bp
from app.store import Store


def create_app(store: Store | None = None) -> Flask:
    app = Flask(__name__)
    app.extensions["store"] = store or Store()
    app.register_blueprint(bp)
    return app
