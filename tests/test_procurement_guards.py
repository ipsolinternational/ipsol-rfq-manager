"""API policy tests with explicit Frappe boundary doubles (not a live-site test)."""
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

BASE = Path(__file__).parents[1] / 'ipsol_rfq_manager'

class Denied(Exception): pass
class Invalid(Exception): pass

class Doc:
    def __init__(self, **values):
        self.__dict__.update(values)
    def get(self, key, default=None): return self.__dict__.get(key, default)
    def check_permission(self, permission):
        if permission in self.get('denied', []): raise Denied(permission)
    def is_new(self): return self.get('_new', False)
    def get_doc_before_save(self): return self.get('_before')
    def __getattr__(self,key): return None


def framework():
    f=types.ModuleType('frappe')
    f.whitelist=lambda *a,**k:lambda fn:fn
    f.throw=lambda message, exception=Invalid: (_ for _ in ()).throw(exception(message))
    f.PermissionError=Denied; f.ValidationError=Invalid
    f.parse_json=lambda value: json.loads(value) if isinstance(value,str) else value
    f.conf={'encryption_key':'test-only-not-production','ipsol_v13_order_guard':1}
    f.db=types.SimpleNamespace(get_value=Mock(),exists=Mock(return_value=False))
    f.get_doc=Mock(); f.get_list=Mock(return_value=[]); f.get_all=Mock(return_value=[])
    f.has_permission=Mock(return_value=True); f.get_roles=Mock(return_value=['Sales User'])
    f.get_cached_value=Mock(return_value=0)
    f.session=Doc(user='sales@example.test')
    utils=types.ModuleType('frappe.utils')
    utils.flt=lambda value, precision=None:round(float(value or 0),precision) if precision is not None else float(value or 0)
    utils.today=lambda:'2026-12-04'; utils.now_datetime=lambda:'2026-12-04 12:00:00'
    return f,utils


def load(name,f,utils):
    spec=importlib.util.spec_from_file_location('test_target_'+name,BASE/(name+'.py'))
    mod=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'frappe':f,'frappe.utils':utils}):spec.loader.exec_module(mod)
    return mod


class DemandMappingTests(unittest.TestCase):
    def setUp(self):
        self.f,self.utils=framework();self.mod=load('opportunity_procurement',self.f,self.utils)
        self.f.throw=lambda message, exception=Invalid: (_ for _ in ()).throw(exception(message))
    def line(self,name,qty=5,**kw):return Doc(name=name,item_code='VALVE',uom='Nos',qty=qty,**kw)
    def test_repeated_item_codes_are_not_merged(self):
        opp=Doc(items=[self.line('demand-a'),self.line('demand-b')])
        self.assertEqual(self.mod.demand_map(opp,[Doc(items=[self.line('rfq-line')])]),{})
    def test_explicit_repeated_line_map_is_retained(self):
        opp=Doc(items=[self.line('demand-a'),self.line('demand-b')])
        self.assertEqual(self.mod.demand_map(opp,[Doc(items=[self.line('rfq-line',ipsol_opportunity_item='demand-b')])]),{'rfq-line':'demand-b'})
    def test_outside_opportunity_reference_is_rejected(self):
        with self.assertRaises(Invalid):self.mod.demand_map(Doc(items=[self.line('ours')]),[Doc(items=[self.line('rfq',ipsol_opportunity_item='other')])])
    def test_unique_exact_line_is_matched_across_rfqs(self):
        result=self.mod.demand_map(Doc(items=[self.line('one')]),[Doc(items=[self.line('rfq-a')]),Doc(items=[self.line('rfq-b')])])
        self.assertEqual(result,{'rfq-a':'one','rfq-b':'one'})
    def test_changed_payload_has_different_request_fingerprint(self):
        one=self.mod.request_fingerprint(selections='["a"]',markup=20,currency='USD')
        two=self.mod.request_fingerprint(selections='["a"]',markup=30,currency='USD')
        self.assertNotEqual(one,two)
    def test_json_key_order_does_not_change_request_fingerprint(self):
        self.assertEqual(self.mod.request_fingerprint(overrides='{"a":10,"b":20}'),self.mod.request_fingerprint(overrides='{"b":20,"a":10}'))
    def test_preview_denies_costing_permission(self):
        self.f.has_permission.return_value=False
        with self.assertRaises(Denied):self.mod.preview_costing('OPP','["x"]',20,'USD')
    def test_request_key_replay_with_changed_payload_is_rejected(self):
        self.mod._read=lambda *args:Doc(name='OPP',company='A')
        self.f.get_list.return_value=[Doc(name='cost',quotation='Q-1')]
        fake=types.ModuleType('ipsol_rfq_manager.costing')
        fake.sign_snapshot=Mock();fake.private_record=lambda name:Doc(name=name)
        fake.verify_snapshot=lambda record:{'request_fingerprint':'a-different-previous-request'}
        with patch.dict(sys.modules,{'ipsol_rfq_manager.costing':fake}),self.assertRaises(Invalid):
            self.mod.create_customer_quotation('OPP','["a"]',20,'USD',request_key='retry-key')
        fake.sign_snapshot.assert_not_called()
    def test_double_selection_cannot_exceed_shared_demand(self):
        base=dict(selectable=True,qty=10,requested_stock_qty=10,conversion_factor=1,minimum_qty=0,rate=10,exchange_rate=1,source_extra_rate=0,demand_key='demand')
        self.mod.compare_items=lambda *a:[dict(base,item_row='a'),dict(base,item_row='b')]
        with self.assertRaises(Invalid):self.mod._selected('OPP',['a','b'],'USD',{'a':6,'b':5})
    def test_partial_split_exactly_covers_shared_demand(self):
        base=dict(selectable=True,qty=10,requested_stock_qty=10,conversion_factor=2,minimum_qty=0,rate=10,exchange_rate=1,source_extra_rate=0,demand_key='demand')
        self.mod.compare_items=lambda *a:[dict(base,item_row='a'),dict(base,item_row='b')]
        rows=self.mod._selected('OPP',['a','b'],'USD',{'a':2,'b':3})
        self.assertEqual(sum(r['qty']*r['conversion_factor'] for r in rows),10)


class CostingIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.f,self.utils=framework();self.mod=load('costing',self.f,self.utils)
        self.record=Doc(opportunity='OPP',company='Company A',quotation='Q-1',currency='USD',costing_snapshot='{"selected_offers":[]}',name='C-1')
        self.record.snapshot_digest=self.mod.sign_snapshot(self.record)
    def test_unsigned_legacy_record_requires_recost(self):
        self.record.snapshot_digest=None
        with self.assertRaises(Invalid):self.mod.verify_snapshot(self.record)
    def test_modified_cost_snapshot_rejected(self):
        self.record.costing_snapshot='{"selected_offers":[{"rate":0.01}]}'
        with self.assertRaises(Invalid):self.mod.verify_snapshot(self.record)
    def test_cross_company_replay_rejected(self):
        self.record.company='Company B'
        with self.assertRaises(Invalid):self.mod.verify_snapshot(self.record)
    def test_signature_accepts_original(self):
        self.assertEqual(self.mod.verify_snapshot(self.record),{'selected_offers':[]})
    def test_unauthorized_approval_rejected(self):
        with self.assertRaises(Denied):self.mod.approve('C-1','Approved','Do it')
        self.f.get_doc.assert_not_called()
    def test_private_record_checks_costing_permission_before_return(self):
        self.record.denied=['read'];self.f.get_doc.return_value=self.record
        with self.assertRaises(Denied):self.mod.private_record('C-1')
    def test_private_record_also_checks_company_access(self):
        self.f.get_doc.side_effect=[self.record,Doc(denied=['read'])]
        with self.assertRaises(Denied):self.mod.private_record('C-1')
    def test_costing_reference_cannot_be_removed_from_quote(self):
        self.f.db.get_value.return_value='C-1'
        with self.assertRaises(Invalid):self.mod._costed_quote(Doc(name='Q-1',ipsol_costing=None))
    def test_quotation_company_must_match_signed_record(self):
        self.f.db.get_value.return_value='C-1';self.f.get_doc.return_value=self.record
        with self.assertRaises(Invalid):self.mod._costed_quote(Doc(name='Q-1',ipsol_costing='C-1',company='Company B',opportunity='OPP',currency='USD'))


class OrderReservationTests(unittest.TestCase):
    def setUp(self):
        self.f,self.utils=framework();self.mod=load('order_integration',self.f,self.utils)
        self.source=Doc(parent='Q-1',item_code='V',uom='Box',stock_uom='Nos',qty=10,conversion_factor=12,rate=10,discount_percentage=0)
        self.parent=Doc(name='Q-1',company='A',docstatus=1,quotation_to='Customer',party_name='C',currency='USD')
        self.f.get_doc.return_value=self.parent
        self.f.db.get_value.side_effect=lambda dt,name,fields,**kw:'src' if kw.get('for_update') else self.source
        self.mod._validate_selected_provenance=Mock()
    def order(self,qty=2,**kw):
        item=Doc(name='line',quotation_item='src',prevdoc_docname='Q-1',item_code='V',qty=qty,uom='Box',stock_uom='Nos',conversion_factor=12,rate=10,discount_percentage=0)
        return Doc(name='SO-NEW',doctype='Sales Order',docstatus=0,company='A',customer='C',items=[item],currency='USD',**kw)
    def test_saved_drafts_are_counted(self):
        self.f.get_all.return_value=[Doc(qty=9,conversion_factor=12)]
        with self.assertRaises(Invalid):self.mod.validate_unique_source(self.order(2))
        self.assertEqual(self.f.get_all.call_args.kwargs['filters']['docstatus'],['<',2])
    def test_valid_partial_order_allowed(self):
        self.f.get_all.return_value=[Doc(qty=8,conversion_factor=12)]
        self.mod.validate_unique_source(self.order(2))
    def test_source_row_locked_before_reservation_query(self):
        trace=[]
        self.f.db.get_value.side_effect=lambda dt,name,fields,**kw:(trace.append('lock') or 'src') if kw.get('for_update') else self.source
        self.f.get_all.side_effect=lambda *a,**k:trace.append('reserved') or []
        self.mod.validate_unique_source(self.order())
        self.assertLess(trace.index('lock'),trace.index('reserved'))
    def test_cross_company_source_rejected(self):
        self.parent.company='B'
        with self.assertRaises(Invalid):self.mod.validate_unique_source(self.order())
    def test_forged_customer_rejected(self):
        order=self.order();order.customer='OTHER'
        with self.assertRaises(Invalid):self.mod.validate_unique_source(order)
    def test_forged_parent_reference_rejected(self):
        order=self.order();order.items[0].prevdoc_docname='Q-OTHER'
        with self.assertRaises(Invalid):self.mod.validate_unique_source(order)
    def test_uom_factor_cannot_be_forged_to_evade_capacity(self):
        order=self.order();order.items[0].conversion_factor=1
        with self.assertRaises(Invalid):self.mod.validate_unique_source(order)
    def test_costed_order_guard_works_when_optional_flag_disabled(self):
        self.f.conf['ipsol_v13_order_guard']=0;self.f.get_all.return_value=[Doc(qty=9,conversion_factor=12)]
        with self.assertRaises(Invalid):self.mod.validate_unique_source(self.order(2,ipsol_costing='cost'))
    def test_costing_reference_cannot_be_removed(self):
        order=self.order();order._before=Doc(ipsol_costing='cost')
        with self.assertRaises(Invalid):self.mod.validate_unique_source(order)
    def test_cancelled_document_does_not_reserve(self):
        order=self.order();order.docstatus=2
        self.mod.validate_unique_source(order)
        self.f.get_all.assert_not_called()


if __name__=='__main__':unittest.main()
