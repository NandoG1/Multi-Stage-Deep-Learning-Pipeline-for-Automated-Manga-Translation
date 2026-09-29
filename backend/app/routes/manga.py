from flask import Blueprint, jsonify
from flask_jwt_extended import (
    jwt_required,
)

manga_bp = Blueprint('manga', __name__)


@manga_bp.route('/translate', methods=['POST'])
def translate():
    print("Translate endpoint called")
    return jsonify({
        "message": "Successfully logged out."
    }), 200
    

@manga_bp.route('/upload', methods=['POST'])
@jwt_required()
def upload():
    print("Upload endpoint called")
    return jsonify({
        "message": "Successfully logged out."
    }), 200

@manga_bp.route('/list', methods=['GET'])
@jwt_required()
def list():
    print("List endpoint called")
    return jsonify({
        "message": "Successfully logged out."
    }), 200

@manga_bp.route('/delete', methods=['DELETE'])
@jwt_required()
def delete():
    print("Delete endpoint called")
    return jsonify({
        "message": "Successfully logged out."
    }), 200

@manga_bp.route('/edit', methods=['PUT'])
@jwt_required()
def edit():
    print("Edit endpoint called")
    return jsonify({
        "message": "Successfully logged out."
    }), 200