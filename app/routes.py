from flask import Blueprint, jsonify

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    return jsonify({"message": "Flask backend is running"})


@bp.get("/health")
def health():
    return jsonify({"status": "ok"})
