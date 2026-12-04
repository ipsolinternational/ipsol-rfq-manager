/* Shared procurement workspace. Confidential calculations stay in protected server records. */
(() => {
    frappe.provide('ipsol.procurement');
    if (ipsol.procurement.installed) return;
    ipsol.procurement.installed = true;
    const api = 'ipsol_rfq_manager.opportunity_procurement.';
    const call = async (method, args, freeze = true) => (await frappe.call({method, args, freeze})).message;
    const esc = value => frappe.utils.escape_html(String(value == null ? '' : value));
    const routeDoc = doc => { frappe.model.sync(doc); frappe.set_route('Form', doc.doctype, doc.name); };
    const ready = frm => {
        if (frm.is_new() || frm.is_dirty()) { frappe.msgprint(__('Save this document before opening procurement.')); return false; }
        return true;
    };
    async function context(frm) {
        if (!ready(frm)) return;
        return call(api + 'resolve_opportunity', {doctype: frm.doctype, name: frm.doc.name});
    }
    function exportFile(method, opportunity, format, currency) {
        const params = new URLSearchParams({opportunity, format});
        if (currency) params.set('currency', currency);
        window.open('/api/method/' + api + method + '?' + params, '_blank', 'noopener');
    }
    function table(area, columns, rows) {
        const tbl = $('<table class="table table-bordered table-sm">').appendTo($('<div class="table-responsive">').appendTo(area));
        const head = $('<tr>').appendTo($('<thead>').appendTo(tbl));
        columns.forEach(c => $('<th>').text(c.label || c).appendTo(head));
        const body = $('<tbody>').appendTo(tbl);
        rows.forEach(row => { const tr = $('<tr>').appendTo(body); columns.forEach(c => $('<td>').text(row[c.key || c] ?? '').appendTo(tr)); });
        return tbl;
    }
    async function offers(frm) {
        const opportunity = await context(frm); if (!opportunity) return;
        const data = await call(api + 'supplier_offers', {opportunity});
        const d = new frappe.ui.Dialog({title: __('Supplier Offers — {0}', [esc(opportunity)]), size: 'extra-large', fields: [{fieldname: 'offers', fieldtype: 'HTML'}]});
        const area = d.fields_dict.offers.$wrapper.empty();
        $('<p>').text(`${data.rfqs.length} RFQs · ${data.offers.length} offers · ${data.offers.filter(o => o.docstatus === 0).length} awaiting price entry`).appendTo(area);
        ['xlsx', 'pdf'].forEach(format => $('<button class="btn btn-default btn-sm mr-2 mb-2" type="button">').text('Export ' + format.toUpperCase()).on('click', () => exportFile('export_offers', opportunity, format)).appendTo(area));
        const columns = [{key:'name',label:'Quotation'},{key:'supplier',label:'Supplier'},{key:'currency',label:'Currency'},{key:'grand_total',label:'Total'},{key:'incoterm',label:'Incoterm'},{key:'named_place',label:'Place'},{key:'delivery',label:'Delivery'},{key:'rating',label:'Rating / 5'},{key:'valid_till',label:'Valid Until'},{key:'payment_terms_template',label:'Payment Terms'},{key:'status_label',label:'Status'}];
        data.offers.forEach(o => { o.status_label = o.superseded ? 'Superseded revision' : o.docstatus === 1 ? 'Submitted' : 'Draft'; if (!o.docstatus) o.grand_total = 'Price entry pending'; });
        const tbl = table(area, columns, data.offers);
        tbl.find('tbody tr').each((i, tr) => {
            const first = $(tr).find('td').first().empty(), o = data.offers[i];
            $('<a href="#">').text(o.name).on('click', event => {event.preventDefault(); d.hide(); frappe.set_route('Form', 'Supplier Quotation', o.name);}).appendTo(first);
        });
        d.show();
    }
    async function compare(frm) {
        const opportunity = await context(frm); if (!opportunity) return;
        let rows = await call(api + 'compare_items', {opportunity});
        if (!rows.length) return frappe.msgprint(__('Enter and submit supplier quotations first.'));
        let busy = false, preview = null;
        const requestKey = 'offer-' + (window.crypto?.randomUUID ? window.crypto.randomUUID() : Date.now() + '-' + Math.random().toString(36).slice(2));
        const selected = new Map();
        const expenseCategories = 'freight\ninsurance\ncustoms_duty\nadditional_customs_duty\nregulatory_duty\nnonrecoverable_tax\nrecoverable_tax\nclearing\nport\ntransport\nbanking\nother';
        const d = new frappe.ui.Dialog({title: __('Compare, Cost and Prepare Customer Quotation'), size:'extra-large', fields:[
            {fieldname:'currency',label:'Selling / Comparison Currency',fieldtype:'Link',options:'Currency',reqd:1,default:rows[0].comparison_currency},
            {fieldname:'profit_method',label:'Profit Method',fieldtype:'Select',options:'markup\nmargin',default:'markup',description:'Markup = profit ÷ cost. Margin = profit ÷ selling revenue.'},
            {fieldname:'markup',label:'Profit (%)',fieldtype:'Float',default:20,reqd:1},
            {fieldname:'allocation_basis',label:'Allocate Expenses By',fieldtype:'Select',options:'value\nquantity\nweight\nvolume',default:'value'},
            {fieldname:'discount_pct',label:'Customer Discount (%)',fieldtype:'Percent',default:0},
            {fieldname:'risk_pct',label:'Contingency / Exchange Risk (%)',fieldtype:'Percent',default:0},
            {fieldname:'commission_pct',label:'Commission on Net Sales (%)',fieldtype:'Percent',default:0},
            {fieldname:'expense_lines',label:'Import / Landed Expenses in Selling Currency',fieldtype:'Table',cannot_add_rows:false,in_place_edit:true,fields:[
                {fieldname:'category',label:'Category',fieldtype:'Select',options:expenseCategories,in_list_view:1,reqd:1},
                {fieldname:'supplier',label:'Supplier (blank = shared)',fieldtype:'Link',options:'Supplier',in_list_view:1},
                {fieldname:'amount',label:'Amount',fieldtype:'Float',in_list_view:1,reqd:1}
            ]},
            {fieldname:'allow_split',label:'Allow split quantities from multiple suppliers for one Opportunity line',fieldtype:'Check',default:0},
            {fieldname:'revision_of',label:'Previous Costing (for a new revision)',fieldtype:'Link',options:'IPSOL Confidential Costing',default:frm.doc.ipsol_costing || ''},
            {fieldname:'comparison',fieldtype:'HTML'},
            {fieldname:'totals',fieldtype:'HTML'}
        ], primary_action_label:__('Preview Cost and Profit'), primary_action: async () => {
            if (busy) return;
            const values = d.get_values(); if (!values) return;
            if (!selected.size) return frappe.msgprint(__('Select at least one eligible offer item.'));
            busy = true; d.get_primary_btn().prop('disabled',true);
            try {
                const args = getArgs(values);
                preview = await call(api + 'preview_costing', args);
                renderPreview(preview);
                d.set_secondary_action(async () => {
                    if (busy) return;
                    const current = d.get_values(); if (!current) return;
                    if (JSON.stringify(getArgs(current)) !== JSON.stringify(args)) { preview = null; return frappe.msgprint(__('Selections or prices changed. Preview the costs again.')); }
                    busy = true; d.get_primary_btn().prop('disabled',true);
                    try {
                        const doc = await call(api + 'create_customer_quotation', {...args, revision_of:current.revision_of || undefined, request_key:requestKey});
                        d.hide(); routeDoc(doc);
                    } finally { busy=false; d.get_primary_btn().prop('disabled',false); }
                });
                d.set_secondary_action_label(__('Create Draft Customer Quotation'));
            } finally { busy=false; d.get_primary_btn().prop('disabled',false); }
        }});
        const area = d.fields_dict.comparison.$wrapper.empty();
        const toolbar = $('<div class="mb-3">').appendTo(area);
        const presets = $('<div class="mb-2">').appendTo(toolbar);
        $('<span class="mr-2">').text('Profit presets:').appendTo(presets);
        for(let pct=10;pct<=100;pct+=10) $('<button type="button" class="btn btn-xs btn-default mr-1">').text(pct+'%').on('click',()=>d.set_value('markup',pct)).appendTo(presets);
        const filter = $('<select class="form-control mb-2" aria-label="Supplier filter">').appendTo(toolbar);
        $('<option>').val('').text('All suppliers').appendTo(filter);
        [...new Set(rows.map(r=>r.supplier))].sort().forEach(s=>$('<option>').val(s).text(s).appendTo(filter));
        const search = $('<input class="form-control mb-2" placeholder="Search item, supplier or RFQ" aria-label="Search offers">').appendTo(toolbar);
        const info = $('<p class="text-muted">').text('Only current, technically compliant and mapped offers can be selected. Lowest / recommended selection requires matching Incoterm, destination, stock UOM and payment terms.').appendTo(toolbar);
        const selectionCount = $('<div class="mb-2 font-weight-bold">').appendTo(area);
        const wrapper = $('<div class="table-responsive" style="max-height:55vh;overflow:auto">').appendTo(area);
        let tbl;
        const visible = () => rows.filter(r=>(!filter.val()||r.supplier===filter.val()) && [r.item_code,r.description,r.rfq,r.supplier].join(' ').toLowerCase().includes(search.val().toLowerCase()));
        function updateCount(){ selectionCount.text(`${selected.size} supplier item rows selected · ${new Set([...selected.values()].map(s=>s.row.demand_key)).size} Opportunity lines`); }
        function select(row, checked) {
            if (checked && !d.get_value('allow_split')) [...selected].forEach(([id,s])=>{if(s.row.demand_key===row.demand_key)selected.delete(id);});
            if (checked) selected.set(row.item_row, selected.get(row.item_row) || {row,qty:Math.min(row.qty,row.requested_stock_qty/row.conversion_factor),override:''});
            else selected.delete(row.item_row);
            updateCount();
        }
        function render(){
            wrapper.empty(); tbl=$('<table class="table table-bordered table-sm">').appendTo(wrapper);
            const h=$('<tr>').appendTo($('<thead>').appendTo(tbl));
            ['Use','Item / RFQ','Supplier / Quote','Qty','UOM','Source Price','Comparable / Stock UOM','Terms / Delivery','Rating','Review / Deviation','Quantity to Offer','Profit Override %'].forEach(x=>$('<th>').text(x).appendTo(h));
            const body=$('<tbody>').appendTo(tbl);
            const matching=visible();
            info.text(matching.length>500 ? `${matching.length} matching offer rows; showing the first 500. Filter by supplier or item to narrow the view. Bulk selection and export include every matching row.` : 'Only current, technically compliant and mapped offers can be selected. Lowest / recommended selection requires matching Incoterm, destination, stock UOM and payment terms.');
            matching.slice(0,500).forEach(row=>{
                const tr=$('<tr>').appendTo(body), entry=selected.get(row.item_row);
                $('<input type="checkbox">').attr('aria-label','Select '+row.item_code+' '+row.supplier).prop({checked:!!entry,disabled:!row.selectable}).on('change',e=>{select(row,e.target.checked);render();}).appendTo($('<td>').appendTo(tr));
                [row.item_code+'\n'+(row.rfq||'Direct Opportunity offer'),row.supplier+'\n'+row.quotation,row.qty,row.uom,row.currency+' '+row.rate,
                 row.normalized_rate==null?'FX missing':row.comparison_currency+' '+Number(row.normalized_rate).toFixed(4)+' / '+row.stock_uom,
                 [row.incoterm,row.named_place,row.delivery,row.delivery_days?row.delivery_days+' days':''].filter(Boolean).join(' · '), row.rating||'Unrated',
                 row.selection_reason||[row.recommended?'Recommended':row.lowest_comparable?'Lowest comparable':'Compliant',row.partial_offer?'Partial offer':'',row.deviation_pct!=null?row.deviation_pct+'% vs median':'',row.technical_deviation].filter(Boolean).join(' · ')
                ].forEach(value=>$('<td style="white-space:pre-line">').text(value).appendTo(tr));
                $('<input type="number" min="0.000001" class="form-control form-control-sm">').attr('aria-label','Selected quantity '+row.item_code).val(entry?.qty ?? Math.min(row.qty,row.requested_stock_qty/row.conversion_factor)).prop('disabled',!entry).on('change',e=>{entry.qty=Number(e.target.value);}).appendTo($('<td>').appendTo(tr));
                $('<input type="number" min="0" max="100" class="form-control form-control-sm" placeholder="Default">').attr('aria-label','Profit override '+row.item_code).val(entry?.override ?? '').prop('disabled',!entry).on('change',e=>{entry.override=e.target.value;}).appendTo($('<td>').appendTo(tr));
            }); updateCount();
        }
        function button(label,fn){$('<button type="button" class="btn btn-default btn-sm mr-2 mb-2">').text(label).on('click',fn).appendTo(toolbar);}
        button('Select All from Supplier',()=>{
            if(!filter.val())return frappe.msgprint(__('Choose a supplier first.'));
            const candidates=visible().filter(r=>r.selectable).sort((a,b)=>a.normalized_rate-b.normalized_rate||a.item_row.localeCompare(b.item_row));
            const seen=new Set(); candidates.forEach(r=>{if(!seen.has(r.demand_key)){select(r,true);seen.add(r.demand_key);}});render();
        });
        function selectBest(flag){
            const groups=new Map(); visible().filter(r=>r.selectable).forEach(r=>{if(!groups.has(r.demand_key))groups.set(r.demand_key,[]);groups.get(r.demand_key).push(r);});
            let skipped=0;
            groups.forEach(group=>{
                const terms=new Set(group.map(r=>JSON.stringify([r.comparison_incoterm,r.comparison_place,r.payment_terms,r.stock_uom])));
                const chosen=group.filter(r=>r[flag]).sort((a,b)=>a.normalized_rate-b.normalized_rate||b.rating-a.rating||a.item_row.localeCompare(b.item_row))[0];
                if(terms.size===1&&chosen)select(chosen,true);else skipped++;
            });render();if(skipped)frappe.msgprint(__('Some lines need manual selection because trade terms differ or comparable / rated offers are unavailable.'));
        }
        button('Select Lowest Comparable',()=>selectBest('lowest_comparable'));
        button('Select Recommended',()=>selectBest('recommended'));
        button('Clear Selection',()=>{selected.clear();render();});
        ['xlsx','pdf'].forEach(format=>button('Export '+format.toUpperCase(),()=>exportFile('export_comparison',opportunity,format,d.get_value('currency'))));
        button('Refresh Currency / Offers',async()=>{rows=await call(api+'compare_items',{opportunity,currency:d.get_value('currency')});selected.clear();render();});
        filter.on('change',render);search.on('input',render);
        function getArgs(values){
            return {opportunity,selections:JSON.stringify([...selected.keys()]),currency:values.currency,markup:values.markup,
                profit_method:values.profit_method,allocation_basis:values.allocation_basis,discount_pct:values.discount_pct||0,risk_pct:values.risk_pct||0,commission_pct:values.commission_pct||0,
                quantities:JSON.stringify(Object.fromEntries([...selected].map(([id,s])=>[id,s.qty]))),
                overrides:JSON.stringify(Object.fromEntries([...selected].filter(([,s])=>s.override!=='').map(([id,s])=>[id,Number(s.override)]))),
                expense_lines:JSON.stringify((values.expense_lines||[]).map(({category,supplier,amount})=>({category,supplier:supplier||undefined,amount}))) };
        }
        function renderPreview(result){
            const area=d.fields_dict.totals.$wrapper.empty();
            $('<h4>').text('Confidential Cost and Profit Preview — '+result.currency).appendTo(area);
            const totals=result.totals;
            table(area,[{key:'label',label:'Measure'},{key:'amount',label:'Amount'}],Object.entries(totals).map(([label,amount])=>({label:label.replaceAll('_',' '),amount:Number(amount).toFixed(2)})));
            table(area,[{key:'item_code',label:'Item'},{key:'supplier',label:'Selected Supplier'},{key:'qty',label:'Qty'},{key:'landed_rate',label:'Landed Unit Cost'},{key:'selling_rate',label:'Selling Unit Price Before Discount'},{key:'margin_pct',label:'Net Margin %'}],result.selected_offers.map(r=>({...r,landed_rate:Number(r.landed_rate).toFixed(4),selling_rate:Number(r.selling_rate).toFixed(4),margin_pct:Number(r.margin_pct).toFixed(2)})));
            $('<p class="text-muted">').text('Only selling prices are placed on the customer quotation. Review taxes, payment terms, validity and print layout before submitting from the Opportunity.').appendTo(area);
        }
        d.show();render();
    }
    async function createSO(frm){
        if(!ready(frm))return;
        const doc=await call('ipsol_rfq_manager.order_integration.prepare_sales_order',{quotation:frm.doc.name});routeDoc(doc);
    }
    async function createPO(frm){
        if(!ready(frm))return;
        let costing=frm.doc.ipsol_costing|| (frm.doctype==='IPSOL Confidential Costing'?frm.doc.name:null);
        let offers=[];
        if(frm.doctype==='Sales Order'){
            const data=await call('ipsol_rfq_manager.order_integration.purchase_sources',{sales_order:frm.doc.name});costing=data.costing;offers=data.offers;
        }
        frappe.prompt([
            {fieldname:'supplier_quotation',label:'Selected Supplier Quotation',fieldtype:offers.length?'Select':'Link',options:offers.length?offers.map(o=>o.name).join('\n'):'Supplier Quotation',reqd:1,description:offers.map(o=>o.name+' — '+o.supplier).join('; ')},
            {fieldname:'sales_order',label:'Submitted Sales Order',fieldtype:'Link',options:'Sales Order',reqd:1,default:frm.doctype==='Sales Order'?frm.doc.name:''}
        ],async values=>routeDoc(await call('ipsol_rfq_manager.order_integration.prepare_purchase_order',{costing,...values})),__('Prepare Selected Supplier Purchase Order'),__('Prepare Draft'));
    }
    async function mapDemand(frm){
        if(!ready(frm))return;
        const data=await call(api+'demand_options',{rfq:frm.doc.name});
        const d=new frappe.ui.Dialog({title:__('Map RFQ Lines to Opportunity Demand'),size:'large',fields:[{fieldname:'mapping',fieldtype:'HTML'}],primary_action_label:__('Save Demand Links'),primary_action:async()=>{
            const mappings={};d.fields_dict.mapping.$wrapper.find('select').each((_,e)=>{if(e.value)mappings[$(e).data('row')]=e.value;});
            await call(api+'map_demand',{rfq:frm.doc.name,mappings:JSON.stringify(mappings)});d.hide();frm.reload_doc();
        }});
        const area=d.fields_dict.mapping.$wrapper.empty();
        data.items.forEach(row=>{
            $('<label>').text(`RFQ line ${row.idx}: ${row.item_code} — ${row.qty} ${row.uom}`).appendTo(area);
            const input=$('<select class="form-control mb-3">').data('row',row.name).appendTo(area);
            $('<option>').val('').text('Choose Opportunity line').appendTo(input);
            data.demand.filter(item=>item.item_code===row.item_code).forEach(item=>$('<option>').val(item.name).text(`Line ${item.idx}: ${item.item_code} — ${item.qty} ${item.uom}`).appendTo(input));
            input.val(row.mapped||'');
        });d.show();
    }
    ipsol.procurement.open = compare;
    ipsol.procurement.offers = offers;
    ['Opportunity','Request for Quotation','Supplier Quotation','Quotation','Sales Order','Purchase Order'].forEach(dt=>frappe.ui.form.on(dt,{refresh(frm){
        if(frm.is_new())return;
        frm.add_custom_button(__('Supplier Offers'),()=>offers(frm),__('Procurement'));
        frm.add_custom_button(__('Compare, Cost and Create Offer'),()=>compare(frm),__('Procurement'));
        if(frm.doc.ipsol_costing)frm.add_custom_button(__('Open Confidential Costing'),()=>frappe.set_route('Form','IPSOL Confidential Costing',frm.doc.ipsol_costing),__('Procurement'));
        if(dt==='Quotation'&&frm.doc.docstatus===1)frm.add_custom_button(__('Prepare Sales Order'),()=>createSO(frm),__('Procurement'));
        if(dt==='Sales Order'&&frm.doc.docstatus===1&&frm.doc.ipsol_costing)frm.add_custom_button(__('Prepare Selected Purchase Order'),()=>createPO(frm),__('Procurement'));
        if(dt==='Request for Quotation'&&frm.doc.docstatus!==2)frm.add_custom_button(__('Map Opportunity Lines'),()=>mapDemand(frm),__('Procurement'));
        if(dt==='Supplier Quotation'&&frm.doc.docstatus===1)frm.add_custom_button(__('Create Offer Revision'),async()=>{if(ready(frm))routeDoc(await call(api+'create_supplier_revision',{supplier_quotation:frm.doc.name}));},__('Procurement'));
    }}));
    frappe.ui.form.on('IPSOL Confidential Costing',{refresh(frm){
        if(frm.is_new())return;
        const reviewArea=frm.fields_dict.costing_preview?.$wrapper;
        if(reviewArea){
            reviewArea.empty();
            if(frm.doc.legacy_unverified)$('<p class="text-warning">').text('This is a legacy, unverified snapshot. Open its Opportunity and generate a new costing before creating source-linked orders.').appendTo(reviewArea);
            else {try{const snapshot=JSON.parse(frm.doc.costing_snapshot||'{}');table(reviewArea,[{key:'item_code',label:'Item'},{key:'supplier',label:'Selected Supplier'},{key:'qty',label:'Qty'},{key:'landed_rate',label:'Landed Unit Cost'},{key:'selling_rate',label:'Selling Unit Price'},{key:'margin_pct',label:'Margin %'}],snapshot.selected_offers||[]);}catch(error){$('<p>').text('Snapshot display could not be loaded.').appendTo(reviewArea);}}
        }
        if(frm.doc.legacy_unverified){frm.add_custom_button(__('Open Opportunity to Re-cost'),()=>frappe.set_route('Form','Opportunity',frm.doc.opportunity),__('Procurement'));return;}
        frm.add_custom_button(__('Prepare Purchase Order'),()=>createPO(frm),__('Procurement'));
        frm.add_custom_button(__('Create Costing Revision'),()=>frappe.set_route('Form','Opportunity',frm.doc.opportunity),__('Procurement'));
        frm.add_custom_button(__('Estimated vs Recorded Costs'),async()=>{
            const result=await call('ipsol_rfq_manager.costing.actual_profitability',{costing:frm.doc.name});
            const d=new frappe.ui.Dialog({title:__('Cost and Profit Review'),size:'large',fields:[{fieldname:'review',fieldtype:'HTML'}]});
            const area=d.fields_dict.review.$wrapper.empty();$('<p>').text(result.basis).appendTo(area);
            table(area,[{key:'metric',label:'Measure'},{key:'amount',label:result.currency}],['estimated_cost','recorded_actual_cost','recoverable_tax','quoted_revenue','estimated_profit','recorded_cost_variance','profit_against_recorded_cost'].map(k=>({metric:k.replaceAll('_',' '),amount:result[k]})));
            if(result.actual){$('<h4>').text('Booked Sales and Recorded Actual Costs').appendTo(area);table(area,[{key:'metric',label:'Measure'},{key:'amount',label:result.actual.company_currency}],['booked_revenue_company_currency','recorded_cost_company_currency','booked_profit_company_currency','final_management_profit'].map(k=>({metric:k.replaceAll('_',' '),amount:result.actual[k]??'Awaiting complete-cost review and invoicing'})));}d.show();
        },__('Costing'));
        frm.add_custom_button(__('Record Actual Cost'),()=>frappe.new_doc('IPSOL Actual Cost',{costing:frm.doc.name,company:frm.doc.company,currency:frm.doc.currency,conversion_rate:1}),__('Costing'));
        frm.add_custom_button(__('Target Price Calculator'),()=>frappe.prompt([
            {fieldname:'target',label:'Target Selling Unit Price',fieldtype:'Float',reqd:1},
            {fieldname:'percentage',label:'Profit (%)',fieldtype:'Float',default:20,reqd:1},
            {fieldname:'profit_method',label:'Profit Method',fieldtype:'Select',options:'margin\nmarkup',default:'margin'},
            {fieldname:'commission_pct',label:'Commission (%)',fieldtype:'Float',default:0}
        ],async values=>{const r=await call('ipsol_rfq_manager.costing.reverse_target',values);frappe.msgprint(__('Maximum landed unit cost: {0}; profit: {1}',[r.maximum_landed_cost.toFixed(4),r.profit.toFixed(4)]));}),__('Costing'));
        if(frappe.user_roles.includes('IPSOL Costing Manager')||frappe.user_roles.includes('System Manager')){
        frm.add_custom_button(__('Complete / Reopen Actual Costs'),()=>frappe.prompt([
            {fieldname:'complete',label:'Confirm all actual purchase costs and expenses are entered',fieldtype:'Check',default:!frm.doc.actual_costs_complete},
            {fieldname:'reason',label:'Completion / Reopening Note',fieldtype:'Small Text',reqd:1}
        ],async values=>{await call('ipsol_rfq_manager.costing.review_actual_costs',{costing:frm.doc.name,...values});frm.reload_doc();}),__('Costing'));
        frm.add_custom_button(__('Approve / Reject'),()=>frappe.prompt([
            {fieldname:'decision',label:'Decision',fieldtype:'Select',options:'Approved\nRejected',reqd:1},
            {fieldname:'reason',label:'Reason',fieldtype:'Small Text',reqd:1}
        ],async values=>{await call('ipsol_rfq_manager.costing.approve',{costing:frm.doc.name,...values});frm.reload_doc();}),__('Costing'));}
    }});
})();
