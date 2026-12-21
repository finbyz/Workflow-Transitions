# Workflow Transitions for ERPNext

Workflow Transitions adds a history, a time clock and reminder emails to the standard Frappe and ERPNext workflow. It is for teams that run approvals through workflows, for example on Sales Orders, Purchase Invoices or Expense Claims, and need to see who moved a document, when, and where it is stuck.

- Full guide with screenshots: [Workflow Transitions for ERPNext](https://finbyz.tech/erpnext/apps/workflow-transition)
- Frappe Cloud Marketplace: [workflow_transitions](https://cloud.frappe.io/marketplace/apps/workflow_transitions)

## What the app adds

### New options on the Workflow form

- **Track State Transitions**: when ticked on an active workflow, the app creates the Server Scripts, custom fields and a client script needed for that DocType. Unticking it removes them.
- **Reminder**: turns on time based reminders for documents of that DocType.
- **Send email as Project condition**: limits reminder mails to users who have a User Permission on the document's Project.

### Progress tab on tracked documents

- A diagram of all workflow states with the role for each state. Reached states get a tick, rejected or cancelled states a cross, and the possible next states a question mark.
- A State Change table with user, role, workflow state and time for each move.
- An approvers table listing the enabled users who hold the role allowed to edit the current state. If the document has a Project, the list is narrowed to users with permission on that Project.

### New DocTypes

- **State Change**: one record per document with its full state history.
- **Document Shift**: working hours for a DocType: start and end of the day, break start and end, overdue time in hours, the role to remind, and Shift Detail rows that set the allowed time, with an optional condition.
- **Workflow Reminder**: created when a document enters a state. It stores the entry time, the target time and the overdue time, counted in working hours only, skipping the break and dates found in the Holiday list.
- **Workflow Email**: per DocType, send an email when a document reaches chosen workflow states, to named users or to roles, with a Jinja message and an optional PDF of a print format. When the new state is Approved, the document's creator is mailed too.

### Automation

- A scheduled job runs every 4 minutes. When the target time passes and the document is still in the same state, users with the role that can move it on get a notification in ERPNext and an email.
- When the overdue time passes and the document is still a draft in the same state, an overdue email follows, once.

### Reports

- **State Change**: pick a DocType to see one row per document with user, role, state and time for each step, or pick one document to see its full history.
- **State Change User**: transactions and average time per user, and for a single document the time taken since the previous state.

## Installation

```bash
cd ~/frappe-bench
bench get-app https://github.com/finbyz/Workflow-Transitions --branch version-16
bench --site your-site install-app workflow_transitions
```

Use `--branch version-15` for Frappe and ERPNext 15. Server Scripts must be allowed on the site, because the app creates them per DocType.

## Set up and first use

1. Open the Workflow for a DocType, for example Sales Order, and tick **Track State Transitions**. Save.
2. Open a document of that DocType and move it through the workflow. The **Progress** tab shows the state diagram and the State Change table.
3. For reminders, create a **Document Shift** for the DocType with working hours, break, overdue hours and at least one Shift Detail row with the allowed time. Then tick **Reminder** on the Workflow.
4. To mail people when a document reaches a state, create a **Workflow Email** for the DocType, add the states and recipients, write the message and tick Is Active and Enable Email Notifications.
5. Open the State Change and State Change User reports to review history and time per user.

## Good to know

- The app works on Frappe workflows only. Documents without an active workflow are not tracked.
- History starts from the moment tracking is switched on. Try it on a test copy of your site first.
- The State Change report is for System Manager. State Change User is for System Manager and three roles (General Manager, Assistant General Manager, Read All Pages) that may not exist on every site.

## Versions

| Branch | Frappe / ERPNext |
| --- | --- |
| version-16 | 16 |
| version-15 | 15 |

## Licence

GNU General Public License v3. See [LICENSE](LICENSE).

## Documentation and support

Built and maintained by [FinByz Tech](https://finbyz.tech/erpnext), an ERPNext partner founded in 2016. More open-source apps: [ERPNext apps by FinByz](https://finbyz.tech/erpnext/apps). Need help with setup or changes? [Contact us](https://finbyz.tech/contact).
