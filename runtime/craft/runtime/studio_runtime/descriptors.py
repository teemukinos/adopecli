"""Operation descriptors: a parameter JSON Schema, a working example and the editing rules.

The schemas in operation_descriptors.json are written by hand from each family's validator.
tools/test_descriptors.py checks them against the validator.
"""
import json
from pathlib import Path
from . import capabilities

SCHEMA_VERSION = 1
HASH_PARAMETERS = ('expected_sha256', 'document_sha256')
_DATA = Path(__file__).with_name('operation_descriptors.json')
_CACHE = {}


def _entries():
    if 'entries' not in _CACHE:
        _CACHE['entries'] = json.loads(_DATA.read_text(encoding='utf-8'))
    return _CACHE['entries']


def rules(source_required, schema):
    """Editing rule ids that apply to an operation, derived from its descriptor."""
    ids = ['source_required', 'revise_from_head'] if source_required else ['one_create_per_project']
    if set(HASH_PARAMETERS) & set(schema.get('required', ())):
        ids.append('edit_requires_previous_hash')
    return ids


def describe(operation):
    entry = _entries().get(operation) if operation in capabilities.OPERATIONS else None
    if entry is None:
        raise ValueError(f'unknown operation {operation!r}; run "dope capabilities" to list the operations')
    descriptor = {'schema_version': SCHEMA_VERSION, 'operation': operation, 'family': operation.split('.')[0],
                  'summary': entry['summary'], 'source_required': entry['source_required'],
                  'parameters': json.loads(json.dumps(entry['parameters'])), 'example': entry['example'],
                  'rules': rules(entry['source_required'], entry['parameters'])}
    fonts = bundled_fonts(operation)
    if fonts:
        # Text renders only in the engine's bundled fonts, and submit refuses others.
        descriptor['fonts'] = fonts
        _restrict_font_family(descriptor['parameters'], list(fonts))
    # Sorted keys make the CLI, describe --all and MCP output byte-identical.
    return json.loads(json.dumps(descriptor, sort_keys=True))


def bundled_fonts(operation):
    """The font families and styles an operation's text may use, or None when it does not check them."""
    if operation == 'interface.create':
        from .interface_scene import FONTS
        return FONTS
    if operation == 'animate.create':
        # Animate picks a face with its bold and italic flags.
        from .animate_text import CATALOG
        fonts = {}
        for face in CATALOG['faces'].values():
            name = {400: 'Regular', 700: 'Bold'}.get(face['weight'])
            if name is None:
                continue  # only faces the bold and italic flags can select
            if face['italic']:
                name = 'Italic' if name == 'Regular' else name + ' Italic'
            fonts.setdefault(face['family'], []).append(name)
        return {family: sorted(styles) for family, styles in sorted(fonts.items())}
    return None


def _restrict_font_family(schema, families):
    if isinstance(schema, dict):
        if isinstance(schema.get('properties'), dict) and 'font_family' in schema['properties']:
            schema['properties']['font_family'] = {**schema['properties']['font_family'], 'enum': families}
            schema['properties']['font_style'] = {
                **schema['properties']['font_style'],
                'description': 'A style of font_family, exactly as listed under fonts (for example Regular or Bold).'}
        for value in schema.values():
            _restrict_font_family(value, families)
    elif isinstance(schema, list):
        for value in schema:
            _restrict_font_family(value, families)


def describe_all():
    return {'schema_version': SCHEMA_VERSION, 'operations': [describe(op) for op in capabilities.OPERATIONS]}


def summaries():
    return {op: _entries()[op]['summary'] for op in capabilities.OPERATIONS}
