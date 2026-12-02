from flask import Blueprint, jsonify

from backend.crud import json_body
from backend.repositories import repository_for

bp = Blueprint('experience', __name__)


@bp.route('/api/experience', methods=['GET'])
def get_experience():
    return jsonify(repository_for('experience.json').list())


@bp.route('/api/experience', methods=['PUT'])
def update_experience():
    data = json_body()
    fields = ('period', 'title', 'org', 'description')
    if not isinstance(data, list) or not all(
        isinstance(item, dict) and all(isinstance(item.get(field), str) for field in fields)
        for item in data
    ):
        return jsonify({'error': 'Expected an array of experience entries with string fields'}), 400
    repository_for('experience.json').save(data)
    return jsonify({'status': 'updated'})
