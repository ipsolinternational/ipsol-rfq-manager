"""Historical backfill paging and out-of-order thread recovery, without a live site."""
from importlib import util
from pathlib import Path
import sys
from types import SimpleNamespace


def load_history(monkeypatch):
    checkpoint = SimpleNamespace(status="Running", pass_number=1, cursor_name="", links_added=0,
                                 scanned=0, snapshot_time="cutoff")
    mail = {"a": "b", "b": "c", "c": "", "d": ""}
    included = set()
    def get_all(dt, filters, **kwargs):
        if dt == "IPSOL Conversation Link":
            return sorted(included.intersection(filters["communication"][1]))
        assert filters["creation"] == ["<=", "cutoff"]
        return [n for n in sorted(mail) if n > filters.get("name", (None, ""))[1]
                and ("in_reply_to" not in filters or mail[n])][:kwargs["limit_page_length"]]
    def process(name, recount_scopes):
        if name == "c" or mail[name] in included:
            included.add(name)
    def update(dt, name, values):
        checkpoint.__dict__.update(values)
    db = SimpleNamespace(get_value=lambda *a, **kw: checkpoint, set_value=update,
                         rollback=lambda: None)
    fake = SimpleNamespace(whitelist=lambda **kw:lambda f:f, get_all=get_all, db=db,
                           enqueue=lambda *a, **kw: None, log_error=lambda **kw: None,
                           get_traceback=lambda:"trace")
    monkeypatch.setitem(sys.modules, "frappe", fake)
    monkeypatch.setitem(sys.modules, "frappe.utils", SimpleNamespace(now_datetime=lambda:"cutoff"))
    monkeypatch.setitem(sys.modules, "ipsol_comms.services.matching", SimpleNamespace(process_communication=process, recount=lambda *a: None))
    monkeypatch.setitem(sys.modules, "ipsol_comms.services.common", SimpleNamespace(key_for=lambda *a: str(a)))
    spec = util.spec_from_file_location("ipsol_history_test", Path(__file__).parents[1]/"services/history.py")
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.BATCH_SIZE = 2
    return module, checkpoint, included


def test_pages_retry_and_reverse_imported_threads(monkeypatch):
    module, checkpoint, links = load_history(monkeypatch)
    module.process_batch(1)
    assert checkpoint.cursor_name == "b"
    module.process_batch(1)  # stale duplicate job cannot advance the cursor
    assert checkpoint.scanned == 2
    for _ in range(20):
        if checkpoint.status == "Completed":
            break
        module.process_batch(checkpoint.pass_number, checkpoint.cursor_name)
    assert checkpoint.status == "Completed"
    assert links == {"a", "b", "c"}  # unrelated email d stays unlinked


def test_failed_batch_keeps_checkpoint(monkeypatch):
    module, checkpoint, _ = load_history(monkeypatch)
    def broken(name, recount_scopes):
        raise ValueError("failure")
    monkeypatch.setattr(module, "process_communication", broken)
    module.process_batch(1)
    assert checkpoint.status == "Paused" and checkpoint.cursor_name == ""
    assert "Communication a" in checkpoint.error_message
