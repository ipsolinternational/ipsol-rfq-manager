"""Pinned Frappe 16.62.0 field-order algorithm used for metadata regressions.

Source: frappe/model/meta.py at 3a3434b95006c233d69641258436151c1b7a244c.
Copyright (c) Frappe Technologies Pvt. Ltd. and Contributors. License: MIT.
The three upstream functions below are copied without behavioral changes;
only AST formatting and the enclosing class name differ.

The MIT License
Copyright (c) 2016-2021 Frappe Technologies Pvt. Ltd. <developers@frappe.io>

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
"""
import json

class PinnedMeta:

    def sort_fields(self):
        """
		Sort fields on the basis of following rules (priority descending):
		- `field_order` property setter
		- `insert_after` computed based on default order for standard fields
		- `insert_after` property for custom fields
		"""
        if (field_order := getattr(self, 'field_order', [])):
            field_order = [fieldname for fieldname in json.loads(field_order) if fieldname in self._fields]
            if len(field_order) == len(self.fields):
                self._update_fields_based_on_order(field_order)
                return
            if self.fields[0].fieldname not in field_order:
                fields_to_prepend = []
                standard_field_found = False
                for fieldname, field in self._fields.items():
                    if getattr(field, 'is_custom_field', False):
                        break
                    if fieldname in field_order:
                        standard_field_found = True
                        break
                    fields_to_prepend.append(fieldname)
                if standard_field_found:
                    field_order = fields_to_prepend + field_order
                else:
                    field_order = fields_to_prepend
        existing_fields = set(field_order) if field_order else False
        insertion_map = {}
        for index, field in enumerate(self.fields):
            if existing_fields and field.fieldname in existing_fields:
                continue
            if not getattr(field, 'is_custom_field', False):
                if existing_fields:
                    insertion_map.setdefault(self.fields[index - 1].fieldname, []).append(field.fieldname)
                else:
                    field_order.append(field.fieldname)
            elif (target_position := getattr(field, 'insert_after', None)):
                original_target = target_position
                if field.fieldtype in ['Section Break', 'Column Break'] and target_position in field_order:
                    for current_field in field_order[field_order.index(target_position) + 1:]:
                        if self._fields[current_field].fieldtype == 'Section Break' or self._fields[current_field].fieldtype == self._fields[original_target].fieldtype:
                            break
                        target_position = current_field
                elif field.fieldtype == 'Tab Break' and target_position in field_order:
                    for current_field in field_order[field_order.index(target_position) + 1:]:
                        if self._fields[current_field].fieldtype == 'Tab Break':
                            break
                        target_position = current_field
                insertion_map.setdefault(target_position, []).append(field.fieldname)
            else:
                field_order.insert(0, field.fieldname)
        if insertion_map:
            _update_field_order_based_on_insert_after(field_order, insertion_map)
        self._update_fields_based_on_order(field_order)

    def _update_fields_based_on_order(self, field_order):
        sorted_fields = []
        for idx, fieldname in enumerate(field_order, 1):
            field = self._fields[fieldname]
            field.idx = idx
            sorted_fields.append(field)
        self.fields = sorted_fields

def _update_field_order_based_on_insert_after(field_order, insert_after_map):
    """Update the field order based on insert_after_map"""
    retry_field_insertion = True
    while retry_field_insertion:
        retry_field_insertion = False
        for fieldname in list(insert_after_map):
            if fieldname not in field_order:
                continue
            custom_field_index = field_order.index(fieldname)
            for custom_field_name in insert_after_map.pop(fieldname):
                custom_field_index += 1
                field_order.insert(custom_field_index, custom_field_name)
            retry_field_insertion = True
    if insert_after_map:
        for fields in insert_after_map.values():
            field_order.extend(fields)
