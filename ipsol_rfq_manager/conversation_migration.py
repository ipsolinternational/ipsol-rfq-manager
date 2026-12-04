"""Prepare legacy read flags before Frappe converts their columns to Check.

This is a migration hook, not an HTTP API. It reads physical table information,
keeps strict SQL mode, and leaves transaction control to Frappe. Changed originals
are durably written to private JSONL files before any corresponding UPDATE.
"""
import base64
from decimal import Decimal, InvalidOperation
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile

import frappe


READ_FIELDS = ("custom_customer_read", "custom_rfq_read")
BATCH_SIZE = 500
SUPPORTED_STORAGE_TYPES = frozenset((
    "char", "varchar", "tinytext", "text", "mediumtext", "longtext", "varbinary",
    "tinyblob", "blob", "mediumblob", "longblob", "tinyint", "smallint", "mediumint",
    "int", "integer", "bigint", "decimal", "numeric", "float", "double", "real", "bool", "boolean",
))
TRUE_TOKENS = frozenset(("true", "yes", "on", "y", "t", "checked", "read"))
FALSE_TOKENS = frozenset(("false", "no", "off", "n", "f", "unchecked", "unread"))


def _normalize(value):
    """Return (checkbox, changed, reason); unknown values stay unread with audit."""
    if value is None:
        return 0, True, "null"
    if isinstance(value, bool):
        return int(value), False, "canonical"
    if isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if number.is_finite():
            normalized = int(number != 0)
            return normalized, number not in (0, 1), "numeric"
        return 0, True, "unrecognized"
    if isinstance(value, (bytes, bytearray, memoryview)):
        try:
            text = bytes(value).decode("utf-8")
        except UnicodeDecodeError:
            return 0, True, "unrecognized"
    elif isinstance(value, str):
        text = value
    else:
        raise ValueError("Unexpected physical read-flag value type; no conversion is safe without an exact backup.")
    if text in ("0", "1"):
        return int(text), False, "canonical"
    token = text.strip().casefold()
    if not token:
        return 0, True, "blank"
    if token in TRUE_TOKENS:
        return 1, True, "boolean"
    if token in FALSE_TOKENS:
        return 0, True, "boolean"
    try:
        number = Decimal(token)
        if number.is_finite():
            return int(number != 0), True, "numeric"
    except InvalidOperation:
        pass
    return 0, True, "unrecognized"


def _original(value):
    """Typed, lossless representation of the database scalar, including bytes."""
    if value is None:
        return {"type": "null", "value": None}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"type": "bytes", "encoding": "base64", "value": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, str):
        return {"type": "str", "value": value}
    if isinstance(value, bool):
        return {"type": "bool", "value": value}
    if isinstance(value, int):
        return {"type": "int", "value": str(value)}
    if isinstance(value, Decimal):
        return {"type": "decimal", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": repr(value)}
    raise ValueError("Unsupported read-flag backup type; migration stopped before updating this batch.")


def _sync_directory(directory):
    descriptor = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _write_backup(records):
    payload = ("\n".join(json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                                    allow_nan=False) for record in records) + "\n").encode("utf-8")
    # Keep recovery evidence outside hosting cleanup of database backup files.
    directory = Path(frappe.get_site_path("private", "files", "ipsol-conversation-read-flags"))
    if directory.is_symlink():
        raise ValueError("The private read-flag backup directory must not be a symbolic link.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    target = directory / (hashlib.sha256(payload).hexdigest() + ".jsonl")
    if target.exists() or target.is_symlink():
        if target.is_symlink():
            raise ValueError("The private read-flag backup must not be a symbolic link.")
        descriptor = os.open(target, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb") as stream:
            if stream.read(len(payload) + 1) != payload:
                raise ValueError("Existing read-flag backup does not match its content hash. No update was performed for this batch.")
            os.fchmod(stream.fileno(), 0o600)
            os.fsync(stream.fileno())
        _sync_directory(directory)
        return str(target)
    descriptor, temporary = tempfile.mkstemp(prefix=".read-flags-", dir=directory)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        _sync_directory(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return str(target)


def prepare_legacy_read_flags():
    """Normalize the two existing columns before schema sync, without committing."""
    result = {"rows_changed": 0, "values_changed": 0, "unknown_values": 0,
              "backup_files": [], "checked_fields": []}
    if not frappe.db.table_exists("Communication", cached=False):
        return result
    description = {row[0]: row for row in frappe.db.describe("Communication")}
    fields = [name for name in READ_FIELDS if name in description]
    for name in fields:
        column = description[name]
        physical_type = str(column[1]).lower()
        if len(column) > 5 and "generated" in str(column[5] or "").lower():
            raise ValueError("Communication." + name + " is a generated column. Review this legacy column before migration; no read flags were changed.")
        match = re.match(r"[a-z]+", physical_type)
        if not match or match.group(0) not in SUPPORTED_STORAGE_TYPES:
            raise ValueError("Communication." + name + " has unsupported physical type " + physical_type +
                             ". Review this legacy column before migration; no read flags were changed.")
    result["checked_fields"] = fields
    if not fields:
        return result
    # Identifiers only come from READ_FIELDS; all data and pagination values bind.
    columns = ", ".join("`" + name + "`" for name in fields)
    last_name = None
    while True:
        where = " WHERE `name` > %s" if last_name is not None else ""
        values = (last_name, BATCH_SIZE) if last_name is not None else (BATCH_SIZE,)
        rows = frappe.db.sql("SELECT `name`, " + columns + " FROM `tabCommunication`" + where +
                             " ORDER BY `name` LIMIT %s FOR UPDATE", values, as_dict=True)
        if not rows:
            break
        audit, updates = [], []
        for row in rows:
            changed = {}
            for name in fields:
                normalized, needs_update, reason = _normalize(row[name])
                if not needs_update:
                    continue
                changed[name] = normalized
                audit.append({"version": 1, "doctype": "Communication", "name": row["name"],
                              "fieldname": name, "original": _original(row[name]),
                              "normalized": normalized, "reason": reason})
            if changed:
                updates.append((row["name"], changed))
        if audit:
            backup = _write_backup(audit)
            result["backup_files"].append(backup)
            for name, changed in updates:
                assignments = ", ".join("`" + field + "` = %s" for field in changed)
                frappe.db.sql("UPDATE `tabCommunication` SET " + assignments + " WHERE `name` = %s",
                              tuple(changed.values()) + (name,))
            result["rows_changed"] += len(updates)
            result["values_changed"] += len(audit)
            unknown = sum(record["reason"] == "unrecognized" for record in audit)
            result["unknown_values"] += unknown
            if unknown:
                logging.getLogger(__name__).warning(
                    "Normalized %s unrecognized Communication read flags to unread. Exact originals are preserved in private backup %s",
                    unknown, backup,
                )
        last_name = rows[-1]["name"]
    return result
