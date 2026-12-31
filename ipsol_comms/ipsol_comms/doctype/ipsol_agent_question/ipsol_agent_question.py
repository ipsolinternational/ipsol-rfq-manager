"""A question, check or approval Claude needs from Ahmad.

Claude creates it; Ahmad answers in the form (or the Action Center) and saves.
The status turns Answered, Claude acts on the answer and marks it Done. With
"Do the same in similar cases" ticked, Claude stores the answer as a rule and
does not ask again.
"""

import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime


class IPSOLAgentQuestion(Document):
    def validate(self):
        if (self.answer or "").strip() and self.status == "Open":
            self.status = "Answered"
            self.answered_by = frappe.session.user
            self.answered_on = now_datetime()

    def after_insert(self):
        # One short email per question, only to the person who must answer.
        if not self.assigned_to or not frappe.db.get_value("User", self.assigned_to, "enabled"):
            return
        link = frappe.utils.get_url_to_form(self.doctype, self.name)
        case = f" ({self.case})" if self.case else ""
        frappe.sendmail(recipients=[self.assigned_to], subject=f"Claude needs you: {self.subject}{case}",
                        message=f"<p><b>{frappe.utils.escape_html(self.kind or 'Question')}</b>{case}</p>"
                                f"<p>{frappe.utils.escape_html(self.question or '').replace(chr(10), '<br>')}</p>"
                                + (f"<p><i>Suggestion: {frappe.utils.escape_html(self.suggested_answer)}</i></p>"
                                   if self.suggested_answer else "")
                                + f"<p><a href='{link}'>Open and answer in ERPNext</a></p>",
                        reference_doctype=self.doctype, reference_name=self.name, now=False)
