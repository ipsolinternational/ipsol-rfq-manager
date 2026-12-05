"""Run installers against a metadata model to test fresh-install/re-run structure.

This is a contract test, not a replacement for bench migrate against a database.
"""
import importlib
import json
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
contracts = json.loads((Path(__file__).parent / 'fixtures/v16_contracts.json').read_text())


class Attr(dict):
    def __getattr__(self, name): return self.get(name)
    def __setattr__(self, name, value): self[name] = value


def wrap(value):
    if isinstance(value, dict): return Attr({k: wrap(v) for k, v in value.items()})
    if isinstance(value, list): return [wrap(v) for v in value]
    return value


records, custom = {}, {}


class Doc(Attr):
    def append(self, field, value):
        self.setdefault(field, []).append(wrap(value))
        return self[field][-1]
    def set(self, field, value): self[field] = wrap(value)
    def insert(self, **kwargs):
        self.setdefault('name', self.get('role_name') or self.get('label'))
        if self.get('doctype') == 'DocType':
            assert self.name not in records, self.name
            records[self.name] = self
        return self
    def save(self, **kwargs):
        if self.doctype == 'DocType': records[self.name] = self
        return self
    def db_set(self, *args, **kwargs): pass


class Meta:
    def __init__(self, dt):
        self.dt = dt
        self.fields = list(custom.get(dt, {}).values())
        native = contracts['doctypes'].get(dt, {})
        self.fields += [wrap(dict(fieldname=k, **v)) for k, v in native.items()]
        if dt in records: self.fields += records[dt].fields
        self.issingle = bool(records.get(dt, {}).get('issingle'))
    def has_field(self, name): return any(f.fieldname == name for f in self.fields)


frappe = types.ModuleType('frappe')
frappe.db = Attr(table_exists=lambda *a, **k: False,
                 exists=lambda dt, name=None, *args, **kwargs: name in records if dt == 'DocType' else False,
                 get_value=lambda *a, **k: None, set_value=lambda *a, **k: None)
frappe.get_meta = Meta
frappe.get_all = lambda *args, **kwargs: []
frappe.clear_cache = lambda **kwargs: None
frappe.throw = lambda msg, *args, **kwargs: (_ for _ in ()).throw(ValueError(msg))
frappe.get_doc = lambda first, name=None: Doc(wrap(first)) if isinstance(first, dict) else records[name]
frappe._dict = Attr
frappe.whitelist = lambda *a, **k: lambda f: f
sys.modules['frappe'] = frappe
for path in ['frappe.custom', 'frappe.custom.doctype', 'frappe.custom.doctype.custom_field', 'frappe.custom.doctype.custom_field.custom_field']:
    sys.modules[path] = types.ModuleType(path)


def create_custom_fields(fields, update=True):
    for dt, values in fields.items():
        for field in values:
            existing = custom.setdefault(dt, {}).get(field['fieldname'])
            if existing and not update: continue
            custom[dt][field['fieldname']] = wrap({**(existing or {}), **field})


sys.modules['frappe.custom.doctype.custom_field.custom_field'].create_custom_fields = create_custom_fields
install = importlib.import_module('ipsol_rfq_manager.install')
install.ensure_fields()
first_counts = {dt: len(doc.fields) for dt, doc in records.items()}
install.ensure_fields()
assert first_counts == {dt: len(doc.fields) for dt, doc in records.items()}, 'Non-idempotent DocType fields'
for dt, doc in records.items():
    fields = [f.fieldname for f in doc.fields]
    assert len(fields) == len(set(fields)), 'Duplicate fields: ' + dt
print(json.dumps({'doctypes': records, 'custom_fields': custom, 'idempotent': True}))
