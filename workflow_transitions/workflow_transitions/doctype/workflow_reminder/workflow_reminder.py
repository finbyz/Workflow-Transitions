# Copyright (c) 2025, finbyz tech and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.email.doctype.notification.notification import get_context
from frappe.model.workflow import get_workflow_safe_globals
import datetime
from frappe.utils import get_url_to_form, now_datetime, validate_email_address

logger = frappe.logger("workflow_reminder")
EXCLUDED_USERS = ("Administrator", "Guest")

class WorkflowReminder(Document):
    def validate(self):
        data = frappe.get_doc("Document Shift", self.doctype_name)
        
        # Default total shift time
        self.total_shift_time = 0

        # Evaluate conditions inside Document Shift child table
        for row in data.shift_details:
            context = get_context(frappe.get_doc(self.doctype_name, self.document_name))
            if not row.condition:
                self.total_shift_time = row.total_time
            else:
                condition_result = frappe.safe_eval(row.condition, None, context)
                if condition_result:
                    self.total_shift_time = row.total_time  # Assuming row.total_time is in hours
        if data.overdue_time:
            self.overdue_shift_time = data.overdue_time
        if data.role:
            self.role = data.role

        # Ensure required fields are available
        if not self.time or not self.total_shift_time:
            frappe.throw("Missing 'time' or 'total_shift_time' for Workflow Reminder calculation")

        from_time = self.time
        total_shift_hours = self.total_shift_time
        start_time = convert_to_time(data.start_time)
        end_time = convert_to_time(data.end_time)
        break_start_time = convert_to_time(data.break_start_time)
        break_end_time = convert_to_time(data.break_end_time)

        # Calculate the target datetime
        target_time = calculate_target_datetime(
            from_time, total_shift_hours, start_time, end_time, break_start_time, break_end_time
        )
        overdue_time = calculate_target_datetime(
            from_time, self.overdue_shift_time, start_time, end_time, break_start_time, break_end_time
        )
        # Store the calculated target time
        self.notification_send_time = target_time
        self.overdue_time = overdue_time

                
def send_reminder(data):
    if data.notification_send:
        return

    try:
        workflow_doc = get_active_workflow(data.doctype_name)
        if not workflow_doc:
            logger.info(f"No active workflow for {data.doctype_name}, skipping reminder {data.name}")
            return

        doc = frappe.get_doc(data.doctype_name, data.document_name)
        roles, users = get_next_action_users(workflow_doc, data.workflow_state, doc)

        if workflow_doc.get("send_email_as_project_condition"):
            users = [user for user in users if check_project_permissions(user, doc)]

        if not users:
            logger.warning(f"No users to remind for {data.doctype_name} {data.document_name} (roles: {', '.join(roles) or 'none'})")
            return

        doc_url = get_url_to_form(data.doctype_name, data.document_name)
        for user in users:
            email_body = f"""
            Dear {user},<br><br>
            This is a reminder to take action on document <a href="{doc_url}"><b>{data.document_name}</b></a> ({data.doctype_name}).<br>
            Current Workflow Stage: <b>{data.workflow_state}</b><br>
            Please review and proceed as per the workflow process.<br>
            """
            notify_user(
                user,
                data,
                data.description or f"Reminder for {data.document_name}",
                "Workflow Reminder Alert",
                email_body,
            )

    except Exception:
        frappe.log_error(title="Workflow Reminder: failed to send reminder", reference_doctype="Workflow Reminder", reference_name=data.name)


def get_active_workflow(doctype):
    workflow = frappe.db.get_value("Workflow", {"document_type": doctype, "is_active": 1}, "name")
    return frappe.get_doc("Workflow", workflow) if workflow else None


def get_next_action_users(workflow_doc, current_state, doc):
    """Return the roles and users that can act on `doc` from `current_state`.

    Conditions are evaluated with the same globals Frappe's workflow uses. A condition
    that refers to `frappe.session` is evaluated once per candidate user, because the
    scheduler always runs as Administrator.
    """
    roles, users = set(), set()
    for transition in workflow_doc.transitions:
        if transition.state != current_state or not transition.allowed:
            continue

        candidates = get_role_users([transition.allowed])
        if "session" in (transition.condition or ""):
            allowed = [user for user in candidates if is_condition_met(transition.condition, doc, user)]
        elif is_condition_met(transition.condition, doc):
            allowed = candidates
        else:
            allowed = []

        if allowed:
            roles.add(transition.allowed)
            users.update(allowed)

    return sorted(roles), sorted(users)


def is_condition_met(condition, doc, user=None):
    if not condition:
        return True

    eval_globals = get_workflow_safe_globals()
    if user:
        eval_globals["frappe"]["session"] = frappe._dict(user=user)

    try:
        return bool(frappe.safe_eval(condition, eval_globals, {"doc": doc.as_dict()}))
    except Exception as e:
        logger.warning(f"Could not evaluate workflow condition {condition!r} for {doc.doctype} {doc.name}: {e}")
        return False


def get_role_users(roles):
    """Enabled users (not Administrator or Guest) that hold any of `roles`."""
    if not roles:
        return []

    users = frappe.get_all(
        "Has Role",
        filters={"parenttype": "User", "role": ["in", list(roles)], "parent": ["not in", EXCLUDED_USERS]},
        pluck="parent",
        distinct=True,
    )
    if not users:
        return []

    return frappe.get_all("User", filters={"name": ["in", users], "enabled": 1}, pluck="name")


def get_user_email(user):
    email = frappe.db.get_value("User", user, "email")
    return validate_email_address(email) if email else None


def notify_user(user, data, notification_subject, email_subject, email_body):
    notification = frappe.new_doc("Notification Log")
    notification.for_user = user
    notification.type = "Alert"
    notification.document_type = data.doctype_name
    notification.document_name = data.document_name
    notification.subject = notification_subject
    notification.insert()

    email = get_user_email(user)
    if not email:
        logger.info(f"User {user} has no valid email, skipping reminder email")
        return

    frappe.sendmail(
        recipients=email,
        subject=email_subject,
        message=email_body,
        now=frappe.flags.in_test,
    )


def check_project_permissions(user, doc):
    all_documents = [doc] + doc.get_all_children()
    
    for d in all_documents:
        meta = frappe.get_meta(d.doctype)
        for row in meta.get_link_fields():
            if row.options == "Project" and ((d.get(row.fieldname) and not frappe.db.exists("User Permission", {"user": user, "allow": "Project","for_value": d.get(row.fieldname)})) or not d.get(row.fieldname)):
                
                return False
    
    return True

def send_notification():
    try:
        workflow_reminders = frappe.get_all(
            "Workflow Reminder",
            fields=["name", "time", "doctype_name", "document_name", "description", "total_shift_time","notification_send_time","workflow_state"],
            filters={"notification_send": 0}
        )
        for reminder in workflow_reminders:
            if reminder.notification_send_time <= now_datetime() and frappe.db.get_value(reminder.doctype_name,reminder.document_name,"workflow_state") == reminder.workflow_state and frappe.db.get_value(reminder.doctype_name,reminder.document_name,"docstatus") == 0:
                workflow_doc = frappe.get_doc("Workflow Reminder", reminder.get("name"))
                send_reminder(workflow_doc)
                workflow_doc.db_set("notification_send", 1)
                
    except Exception as e:
        frappe.log_error(f"Error in sending notification {str(e)}", "Workflow Reminder Error")

def convert_to_time(value):
    """Convert timedelta or string to time object."""
    if isinstance(value, datetime.timedelta):
        return (datetime.datetime.min + value).time()
    elif isinstance(value, str):
        return datetime.datetime.strptime(value, "%H:%M:%S").time()
    return value  # Already a time object

def is_holiday(date):
    if frappe.db.exists("Holiday", {"holiday_date": date}):
        return True
    return False


def calculate_target_datetime(from_time, total_shift_hours, start_time, end_time, break_start_time, break_end_time):
    """Calculate the target datetime when total_shift_hours are completed considering breaks and holidays."""

    # ✅ Safe datetime parsing with or without microseconds
    if isinstance(from_time, str):
        try:
            from_time = datetime.datetime.strptime(from_time, "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:
            from_time = datetime.datetime.strptime(from_time, "%Y-%m-%d %H:%M:%S")

    if total_shift_hours <= 0:
        return from_time  # No work required

    total_required = datetime.timedelta(hours=total_shift_hours)
    total_counted = datetime.timedelta()
    current_time = from_time

    while total_counted < total_required:
        current_date = current_time.date()

        # ✅ Skip holiday
        if is_holiday(current_date):
            current_time = datetime.datetime.combine(current_date + datetime.timedelta(days=1), start_time)
            continue

        # ✅ Shift timings for the day
        shift_start = datetime.datetime.combine(current_date, start_time)
        shift_end = datetime.datetime.combine(current_date, end_time)
        break_start = datetime.datetime.combine(current_date, break_start_time)
        break_end = datetime.datetime.combine(current_date, break_end_time)

        # If current time is before shift start, move to shift start
        if current_time < shift_start:
            current_time = shift_start

        # If current time is after shift end, move to next day's shift start
        if current_time >= shift_end:
            current_time = datetime.datetime.combine(current_date + datetime.timedelta(days=1), start_time)
            continue

        # ✅ Calculate working period before break
        work_end = min(shift_end, break_start)

        if current_time < work_end:
            available = work_end - current_time
            if total_counted + available >= total_required:
                return current_time + (total_required - total_counted)
            total_counted += available
            current_time = break_end  # Skip break
            continue

        # ✅ After break
        if current_time >= break_end and current_time < shift_end:
            available = shift_end - current_time
            if total_counted + available >= total_required:
                return current_time + (total_required - total_counted)
            total_counted += available
            current_time = datetime.datetime.combine(current_date + datetime.timedelta(days=1), start_time)
            continue

        # ✅ If inside break, skip to break end
        if break_start <= current_time < break_end:
            current_time = break_end
            continue

        # ✅ Else move to next day
        current_time = datetime.datetime.combine(current_date + datetime.timedelta(days=1), start_time)

    # Safety net return (should not hit ideally)
    return current_time

def send_overdue_notification():
    try:
        overdue_reminders = frappe.get_all(
            "Workflow Reminder",
            fields=["name", "doctype_name", "document_name", "description", "overdue_shift_time","overdue_time","workflow_state"],
            filters={"notification_send": 1, "overdue_notification_send": 0, "overdue_shift_time": [">", 0]}
        )
        for reminder in overdue_reminders:
            if reminder.overdue_time <= now_datetime() and frappe.db.get_value(reminder.doctype_name,reminder.document_name,"workflow_state") == reminder.workflow_state and frappe.db.get_value(reminder.doctype_name,reminder.document_name,"docstatus") == 0:
                workflow_doc = frappe.get_doc("Workflow Reminder", reminder.get("name"))
                send_overdue_email_reminder(workflow_doc)
                workflow_doc.db_set("overdue_notification_send", 1)
                
    except Exception as e:
        frappe.log_error(f"Error in sending overdue notification {str(e)}", "Workflow Reminder Error")
        # Check if overdue time is set and send notification
                
        
def send_overdue_email_reminder(data):
    try:
        logger.debug(f"Overdue reminder {data.name} for {data.doctype_name} {data.document_name}, role {data.role}")

        if not data.role:
            logger.warning(f"Workflow Reminder {data.name} has no role, skipping overdue reminder")
            return

        workflow_doc = get_active_workflow(data.doctype_name)
        if not workflow_doc:
            logger.info(f"No active workflow for {data.doctype_name}, skipping overdue reminder {data.name}")
            return

        doc = frappe.get_doc(data.doctype_name, data.document_name)
        next_roles, next_users = get_next_action_users(workflow_doc, data.workflow_state, doc)
        role_list = ", ".join(next_roles)
        users_list_html = "<br>".join(filter(None, (get_user_email(user) for user in next_users)))

        recipients = get_role_users([data.role])
        if not recipients:
            logger.warning(f"No users found for role {data.role}, skipping overdue reminder {data.name}")
            return

        doc_link = get_url_to_form(data.doctype_name, data.document_name)
        for user in recipients:
            email_body = f"""
            Dear User,<br><br>
            The following document has been delayed for more than the expected time:<br>
            <b>Document Type:</b> {data.doctype_name}<br>
            <b>ID:</b> {data.document_name}<br>
            <b>Role Holder(s) Responsible for Next Action:</b> {role_list}<br><br>
            <b>Users with Next Roles:</b><br>
            {users_list_html}<br><br>
            <b>Document Link:</b> <a href="{doc_link}">{data.document_name}</a><br><br>
            Please coordinate with the responsible Role Holders to expedite the Approval/Rejection on the Document.<br>
            Thank you and have a nice day.
            """

            notify_user(
                user,
                data,
                f"Overdue Reminder for {data.document_name}",
                "Workflow Overdue Reminder Alert",
                email_body,
            )

    except Exception:
        frappe.log_error(title="Workflow Reminder: failed to send overdue reminder", reference_doctype="Workflow Reminder", reference_name=data.name)
