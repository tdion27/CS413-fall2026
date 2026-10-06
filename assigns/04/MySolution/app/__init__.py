"""Flask application factory for the LAMBDA MVC front-end."""

from __future__ import annotations

from flask import Flask

from backend import Backend
from lambda_adapter import LambdaBackend
from model import ApplicationModel

from .controller import Controller


def create_app(model: ApplicationModel | None = None, backend: Backend | None = None) -> Flask:
    """Create an application with injectable model and backend dependencies."""

    app = Flask(__name__)
    controller = Controller(model or ApplicationModel(), backend or LambdaBackend())
    app.config["CONTROLLER"] = controller

    @app.route("/", methods=["GET", "POST"])
    def index():
        return controller.handle_request()

    return app

